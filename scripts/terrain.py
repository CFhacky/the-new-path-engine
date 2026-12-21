"""Continuous 3-D boxes. Distances are feet. Boundary contact blocks solid geometry."""

import math


def require(ok, message):
    if not ok:
        raise ValueError(message)


def point(p):
    require(
        isinstance(p, list)
        and len(p) == 3
        and all(type(x) in (int, float) and math.isfinite(x) for x in p),
        "expected finite [x,y,z]",
    )
    return p


def interval(a, b, box):
    lo, hi = 0.0, 1.0
    for x, y, l, h in zip(a, b, box["min"], box["max"]):
        if x == y:
            if not l <= x <= h:
                return None
        else:
            u, v = sorted(((l - x) / (y - x), (h - x) / (y - x)))
            lo, hi = max(lo, u), min(hi, v)
            if lo > hi:
                return None
    if "radius" in box:
        center = [(l + h) / 2 for l, h in zip(box["min"], box["max"])]
        delta = [y - x for x, y in zip(a, b)]
        offset = [x - y for x, y in zip(a, center)]
        aa = sum(x * x for x in delta)
        bb = sum(x * y for x, y in zip(delta, offset))
        cc = sum(x * x for x in offset) - box["radius"] ** 2
        if not aa:
            return (lo, hi) if cc <= 0 else None
        disc = bb * bb - aa * cc
        if disc < 0:
            return None
        lo = max(lo, (-bb - math.sqrt(disc)) / aa)
        hi = min(hi, (-bb + math.sqrt(disc)) / aa)
        if lo > hi:
            return None
    return lo, hi


def crossed_reach_exit(start, end, center, reach):
    """Fraction at exit when both endpoints lie outside a crossed reach sphere."""
    if reach <= 0 or min(math.dist(start, center), math.dist(end, center)) <= reach:
        return None
    span = interval(start, end, dict(
        min=[x - reach for x in center], max=[x + reach for x in center], radius=reach
    ))
    if span is None or span[1] - span[0] <= 1e-10:
        return None
    return span[1]


# Concealment from areas. An "obscuring" zone (Fog Cloud, Obscuring Mist,
# Solid Fog) blocks sight through it beyond 5 feet, total concealment; a
# creature seen through it within 5 feet has concealment, a 20% miss chance
# (OpenTemple SpellEffectCallbacks2.cs:707-722 Fog Cloud and :1534-1549
# Obscuring Mist: 20 at 5 feet or less, else 50; roster.Turn.concealment).
# A "solid_fog" zone holds a creature that moves from inside it to 5 feet
# of speed (OpenTemple SpellEffectCallbacks.cs:4293-4301,
# solidFogMoveRestriction caps both movement speeds at 5; roster.Turn.fogbound).
OBSCURING = "obscuring"
OBSCURED_REACH = 5
OBSCURED_CHANCE = 20
SOLID_FOG = "solid_fog"
SOLID_FOG_SPEED = 5


def active(zones, turn):
    return [z for z in zones if z.get("start", 1) <= turn <= z.get("end", math.inf)]


def within_cone(origin, aim, point, length):
    """Point model of a 90-degree cone with Euclidean distance."""
    axis = [b - a for a, b in zip(origin, aim)]
    offset = [b - a for a, b in zip(origin, point)]
    axis_length = math.hypot(*axis)
    distance = math.hypot(*offset)
    projection = sum(a * b for a, b in zip(axis, offset))
    return (axis_length > 0 and distance <= length
            and projection >= axis_length * distance / math.sqrt(2))


# LINE_AREA (abilities.validate_effect): a line is 5 feet wide unless its
# effect gives "line_width".
LINE_WIDTH = 5


def within_line(origin, aim, point, length, width=LINE_WIDTH):
    """Point model of a line ``width`` feet wide from origin toward aim,
    ``length`` feet long, with Euclidean distance."""
    axis = [b - a for a, b in zip(origin, aim)]
    offset = [b - a for a, b in zip(origin, point)]
    axis_length = math.hypot(*axis)
    distance = math.hypot(*offset)
    projection = sum(a * b for a, b in zip(axis, offset))
    if not axis_length > 0 or projection < 0:
        return False
    along = projection / axis_length
    across = distance * distance - along * along
    half = width / 2
    return along <= length and across <= half * half


def tags(zones, p):
    return {tag for z in zones if interval(p, p, z) for tag in z["tags"]}


def validate(zones):
    for z in zones:
        require(
            set(z) <= {"min", "max", "tags", "start", "end", "radius", "owner", "effects", "pulse",
                       "enter", "drift", "away", "seek"}
            and all(x <= y for x, y in zip(point(z["min"]), point(z["max"]))),
            "invalid zone",
        )
        if set(z) & {"owner", "effects", "pulse", "enter", "drift", "away", "seek"}:
            # A persistent area (roster.Turn.area): its caster's index and
            # the effects it applies each round, on a sphere with a lifetime.
            require(
                type(z.get("owner")) is int and z["owner"] >= 0
                and isinstance(z.get("effects"), list) and z["effects"]
                and all(isinstance(e, dict) and e.get("target") == "other"
                        and e.get("op") in ("energy", "mod", "entangle") for e in z["effects"])
                and "radius" in z and "start" in z and "end" in z
                and z.get("pulse", "occupant") == "occupant"
                and z.get("enter", "each") in ("each", "turn")
                # A drifting area carries where its caster stood when it
                # was cast; drift and seek are whole feet.
                and ("drift" in z) == ("away" in z)
                and not ("drift" in z and "seek" in z)
                and all(type(z.get(k, 1)) is int and z.get(k, 1) >= 1 for k in ("drift", "seek")),
                "invalid persistent area",
            )
            if "away" in z:
                point(z["away"])
        require(
            isinstance(z["tags"], list) and all(isinstance(t, str) for t in z["tags"]),
            "invalid tags",
        )
        if "radius" in z:
            require(
                type(z["radius"]) in (int, float)
                and z["radius"] > 0
                # A moved area's corners are shifted floats (roster.Turn.move_area).
                and all(abs(h - l - 2 * z["radius"]) <= 1e-6 for l, h in zip(z["min"], z["max"])),
                "invalid sphere",
            )
        require(1 <= z.get("start", 1) <= z.get("end", math.inf), "invalid zone lifetime")


def clear(zones, a, b, blocked):
    return not any(blocked.intersection(z["tags"]) and interval(a, b, z) for z in zones)


def cost(zones, a, b, rough=True):
    """The feet a->b costs: rough ground adds its overlap, unless the mover
    ignores it (``rough=False``: 40K Crawler, "not penalised for difficult
    terrain")."""
    require(clear(zones, a, b, {"solid", "barrier"}), "blocked segment")
    length = math.dist(a, b)
    if a[2] or b[2] or not rough:
        return length
    spans = sorted(t for z in zones if "rough" in z["tags"] and (t := interval(a, b, z)))
    end = extra = 0.0
    for l, h in spans:
        extra += max(0, h - max(l, end))
        end = max(end, h)
    return length * (1 + extra)


def visible(zones, x, y, optical_range=0):
    a, b = x["position"], y["position"]
    distance = math.dist(a, b)
    if not clear(zones, a, b, {"solid", "opaque"}):
        return False
    if distance <= x.get("true_sight", -1):
        return True
    if y.get("invisible"):
        return False
    blocked = {"fog"}
    if distance > OBSCURED_REACH:
        blocked.add(OBSCURING)
    if distance > x.get("darkvision", -1) and not all("light" in tags(zones, p) for p in (a, b)):
        blocked.add("magical_darkness" if optical_range and distance <= optical_range else "dark")
    return distance <= x.get("sight", math.inf) and clear(zones, a, b, blocked)


def route(zones, start, end, waypoints=(), clearance=0.5, fly=False, ceiling=None):
    """Shortest legal polyline on supplied points and padded box corners; a
    flier never climbs above ``ceiling`` (40K Hoverer)."""
    import heapq, itertools

    require(clearance > 0, "positive clearance required")
    points = [point(start), point(end), *[point(p) for p in waypoints]]
    for z in zones:
        if not set(z["tags"]).intersection({"solid", "barrier", "rough"}):
            continue
        bounds = [(l - clearance, h + clearance) for l, h in zip(z["min"], z["max"])]
        over = z["max"][2] + clearance
        bounds[2] = sorted(set([start[2], end[2]] + ([over] if fly and (ceiling is None or over <= ceiling)
                                                     else [])))
        points.extend(list(p) for p in itertools.product(*bounds))
    queue = [(0, 0, [])]
    seen = set()
    while queue:
        total, i, path = heapq.heappop(queue)
        if i in seen:
            continue
        seen.add(i)
        if i == 1:
            return path
        for j, b in enumerate(points):
            if j in seen or (not fly and b[2] != start[2]):
                continue
            if clear(zones, points[i], b, {"solid", "barrier"}):
                heapq.heappush(queue, (total + cost(zones, points[i], b), j, path + [b]))
    raise ValueError("no route on supplied graph")


def advance(zones, start, end, speed, fly=0, ceiling=None):
    """Return the legal prefix for one movement allowance, including terrain costs."""
    path = route(zones, start, end, fly=bool(fly), ceiling=ceiling)
    remaining = 1.0
    result = []
    for dest in path:
        rate = fly if start[2] or dest[2] else speed
        require(rate > 0, "movement mode unavailable")
        distance = cost(zones, start, dest)
        if distance <= remaining * rate:
            result.append(dest)
            remaining -= distance / rate
            start = dest
            continue
        low, high = 0.0, 1.0
        for _ in range(50):
            mid = (low + high) / 2
            p = [a + (b - a) * mid for a, b in zip(start, dest)]
            if cost(zones, start, p) <= remaining * rate:
                low = mid
            else:
                high = mid
        if low:
            result.append([a + (b - a) * low for a, b in zip(start, dest)])
        break
    return result
