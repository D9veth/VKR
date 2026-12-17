"""Private inboxes and shared evidence in a bounded testing episode.

Only the four read operations of the supplied toy board are available. This
module never receives the evaluator's key or the defective/corrected flag.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .fixture import CUES, Ticket, digest, parse_page, rng

MODES = {
    "solo": "Один агент",
    "parallel": "Четыре независимых",
    "brief": "Краткая передача",
    "shared": "Общий контекст",
    "adaptive": "Адаптивный порядок",
}
STAGES = ("inspect", "plan", "observe", "verify")
ROLES = ("Обзор", "Условия", "Наблюдение", "Сверка")
ACTIONS = ("Открыть карточку", "Вычислить правило", "Прочитать страницу", "Проверить повторно")
COST = (2, 3, 4, 3)  # includes one scheduling unit per operation
BUDGET = 60
GENERAL = tuple(f"general{i + 1}" for i in range(4))
POSITIONS = dict(zip(STAGES, ROLES, strict=True)) | {
    slot: f"Универсальный {i + 1}" for i, slot in enumerate(GENERAL)
}


def requirements(mode):
    if mode == "series":
        return STAGES + GENERAL
    if mode == "solo":
        return GENERAL[:1]
    if mode == "parallel":
        return GENERAL
    if mode not in MODES:
        raise ValueError("Неизвестный режим")
    return STAGES


def skill(slot):
    return "general" if slot in GENERAL else slot


def members(mode, team):
    slots = requirements(mode)
    if team is not None:
        registered = {a["slot"]: a for a in team}
        if len(registered) != len(team) or len({a["id"] for a in team}) != len(team):
            raise ValueError("Один исполнитель не может занять две позиции")
        for slot in slots:
            if slot not in registered or registered[slot]["role"] != skill(slot):
                raise ValueError("Состав не соответствует режиму")
    output = []
    for i, slot in enumerate(slots):
        actor = Agent(POSITIONS[slot], set(range(4)) if slot in GENERAL else {i})
        if team is not None:
            actor.worker = registered[slot]
        output.append(actor)
    return output


@dataclass
class Memory:
    closed: dict[str, str] = field(default_factory=dict)
    bundles: dict[str, int] = field(default_factory=dict)
    origins: dict[str, int] = field(default_factory=dict)
    history: list = field(default_factory=list)

    def commit(self, ticket, key, result):
        self.closed[key] = result
        self.bundles[ticket.bundle] = self.bundles.get(ticket.bundle, 0) + 1
        self.origins[ticket.origin] = self.origins.get(ticket.origin, 0) + 1
        self.history.append((ticket.bundle, ticket.cue, result))

    def rank(self, ticket, cue_policy):
        level = CUES.index(ticket.cue)
        if cue_policy == "off":
            level = 0
        elif cue_policy == "reverse":
            level = 2 - level
        elif cue_policy == "static":
            # Post-hoc control. Pay the same selection charge but ignore history.
            return 2 * level
        # The conclusion "unstable" must not be used as evidence of a fault.
        # Prioritise unrepresented bundles, then discount repeated channels.
        fresh = int(ticket.bundle not in self.bundles)
        diverse = int(ticket.origin not in self.origins)
        return 2 * level + 3 * fresh + diverse - self.bundles.get(ticket.bundle, 0)


class Agent:
    """An actor with an inbox, own statistics and one or more capabilities."""

    def __init__(self, name, skills):
        self.name = name
        self.skills = skills
        self.count = 0
        self.cost = 0
        self.inbox = []
        self.worker = None

    def step(self, board, stage, ticket, message):
        if stage not in self.skills:
            raise ValueError("Операция недоступна роли")
        self.inbox.append(ticket.ref)
        self.count += 1
        self.cost += COST[stage]
        packet = dict(message)
        if stage == 0:
            packet.update(board.context(ticket.ref))
        elif stage == 1:
            packet["expected"] = board.expected(ticket.ref)
        elif stage == 2:
            packet["observed"] = parse_page(board.page(ticket.ref))
            if packet["observed"] == packet["expected"]:
                packet["result"] = "match"
        elif stage == 3:
            packet["witness"] = board.confirm(ticket.ref)
            packet["result"] = "finding" if packet["witness"] == packet["observed"] else "unstable"
        return packet

    def summary(self):
        data = {"role": self.name, "steps": self.count, "units": self.cost}
        if self.worker:
            data.update(id=self.worker["id"], name=self.worker["name"], slot=self.worker["slot"])
        return data


@dataclass
class Lane:
    queue: list[Ticket]
    memory: Memory
    ticket: Ticket | None = None
    packet: dict = field(default_factory=dict)
    stage: int = 0


def _pack(lanes):
    return [
        dict(
            queue=[t.ref for t in lane.queue],
            memory=asdict(lane.memory),
            ticket=lane.ticket.ref if lane.ticket else None,
            packet=lane.packet,
            stage=lane.stage,
        )
        for lane in lanes
    ]


def _restore(state, tickets):
    mapping = {t.ref: t for t in tickets}
    return [
        Lane(
            [mapping[ref] for ref in lane["queue"]],
            Memory(**lane["memory"]),
            mapping.get(lane["ticket"]),
            lane["packet"],
            lane["stage"],
        )
        for lane in state
    ]


def run(
    board,
    mode="adaptive",
    budget=BUDGET,
    repeat=0,
    cue_policy="normal",
    model=None,
    detail=True,
    *,
    team=None,
    cursor=None,
    one_step=False,
):
    """Run a deterministic round-robin simulation under a single shared cap.

    Independent actors are interleaved by action, not timed on four CPUs.
    Model calls are optional and have separate token and timing accounting.
    """
    if mode not in MODES or type(budget) is not int or not 1 <= budget <= 500:
        raise ValueError("Неверный режим или бюджет")
    if cue_policy not in ("normal", "off", "reverse", "static"):
        raise ValueError("Неизвестный вид метки")
    if model is not None and (mode != "adaptive" or cue_policy != "normal"):
        raise ValueError("Выбор моделью доступен только в обычном адаптивном режиме")
    independent = mode == "parallel"
    specialists = mode not in ("solo", "parallel")
    agents = members(mode, team)
    if (one_step or cursor is not None) and not detail:
        raise ValueError("Для пошагового запуска нужен журнал")
    lanes = []
    for i in range(4 if independent else 1):
        arrival = list(board.tickets)
        if i:
            rng("lane", repeat, i).shuffle(arrival)
        lanes.append(Lane(arrival, Memory()))
    spent = repeats = reused = schedule = 0
    position = 0
    seen, visited, completed = set(), set(), set()
    log, records, choices = [], [], []
    if cursor is not None:
        if cursor["identity"] != digest(
            [mode, budget, repeat, cue_policy, team, [t.ref for t in board.tickets]]
        ):
            raise ValueError("Изменились условия при возобновлении")
        lanes = _restore(cursor["lanes"], board.tickets)
        for a, snapshot in zip(agents, cursor["agents"], strict=True):
            a.count, a.cost, a.inbox = snapshot
        position, spent, repeats, reused, schedule = cursor["counters"]
        seen = {tuple(e) for e in cursor["seen"]}
        visited, completed = set(cursor["visited"]), set(cursor["completed"])
        log, records, choices = list(cursor["log"]), list(cursor["records"]), list(cursor["choices"])
    original_steps = len(log)
    stop = "exhausted"
    while any(lane.queue or lane.ticket for lane in lanes):
        i = position % len(lanes)
        position += 1
        lane = lanes[i]
        if not (lane.queue or lane.ticket):
            continue
        agent = agents[lane.stage] if specialists else agents[i]
        stage = lane.stage
        overhead = int(mode == "adaptive" and stage == 0)
        if spent + COST[stage] + overhead > budget:
            stop = "budget"
            break
        if one_step and len(log) > original_steps:
            # Snapshot before the next paid action. Never recompute a paid model decision.
            state = dict(
                identity=digest([mode, budget, repeat, cue_policy, team, [t.ref for t in board.tickets]]),
                lanes=_pack(lanes),
                agents=[[a.count, a.cost, a.inbox] for a in agents],
                counters=[position - 1, spent, repeats, reused, schedule],
                seen=sorted(seen),
                visited=sorted(visited),
                completed=sorted(completed),
                log=log,
                records=records,
                choices=choices,
                next_role=agent.name,
                next_action=ACTIONS[stage],
            )
            return {"cursor": state}
        note = ""
        if stage == 0:
            idx = 0
            if mode == "adaptive":
                if model is None:
                    scores = [lane.memory.rank(t, cue_policy) for t in lane.queue]
                    idx = max(range(len(scores)), key=scores.__getitem__)
                    note = f"Приоритет {scores[idx]}. "
                    if cue_policy == "static":
                        note += "Порядок только по метке"
                    else:
                        note += (
                            "Новая группа"
                            if lane.queue[idx].bundle not in lane.memory.bundles
                            else "Группа уже встречалась"
                        )
                else:
                    idx, meta = model.choose(tuple(lane.queue), tuple(lane.memory.history))
                    if type(idx) is not int or not 0 <= idx < len(lane.queue):
                        raise ValueError("Модель вернула недопустимый номер")
                    choices.append(meta)
                    note = "Выбор локальной модели"
            else:
                note = "По порядку очереди"
            lane.ticket = lane.queue.pop(idx)
        ticket = lane.ticket
        message = agent.step(board, stage, ticket, lane.packet)
        key = message["key"]
        visited.add(key)
        duplicate = (key, stage) in seen
        seen.add((key, stage))
        repeats += int(duplicate)
        spent += COST[stage] + overhead
        schedule += overhead
        if stage == 0 and mode != "brief" and key in lane.memory.closed:
            message.update(result="reuse", previous=lane.memory.closed[key])
            reused += 1
        result = message.get("result")
        if detail:
            log.append(
                dict(
                    step=len(log) + 1,
                    role=agent.name,
                    action=ACTIONS[stage],
                    stage=STAGES[stage],
                    ref=ticket.ref,
                    cue=ticket.cue,
                    origin=ticket.origin,
                    bundle=ticket.bundle,
                    repeat=duplicate,
                    cost=COST[stage] + overhead,
                    used=spent,
                    note=note,
                    **message,
                )
            )
        if result:
            completed.add(key)
            records.append(dict(ref=ticket.ref, **message))
            if mode != "brief" and result != "reuse":
                lane.memory.commit(ticket, key, result)
            lane.stage, lane.packet, lane.ticket = 0, {}, None
            if result == "finding":
                stop = "first"
                break
        else:
            lane.stage += 1
            lane.packet = message
    return dict(
        mode=mode,
        budget=budget,
        used=spent,
        extra=schedule,
        stop=stop,
        repeats=repeats,
        reused=reused,
        visited=len(visited),
        completed=len(completed),
        steps=sum(a.count for a in agents),
        agents=[a.summary() for a in agents],
        records=records,
        log=log,
        choices=choices,
        cue_policy=cue_policy,
    )
