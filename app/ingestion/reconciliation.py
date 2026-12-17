"""Reviewed MLB seed crosswalk. Never infer an unfamiliar person's identity."""

import unicodedata

PLAYER_IDS = {
    "Aaron Judge": "592450",
    "Mookie Betts": "605141",
    "Julio Rodriguez": "677594",
    "Gerrit Cole": "543037",
    "Justin Verlander": "434378",
    "Luis Castillo": "622491",
}
TEAM_ALIASES = {"OAK": "ATH", "ARI": "AZ"}


def normalized(value):
    return "".join(
        c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c)
    ).casefold()


def seed_candidate(db, model, provider, record):
    if provider != "mlb":
        return None
    if model.__tablename__ == "teams":
        candidates = [
            t
            for t in db.query(model).all()
            if TEAM_ALIASES.get(t.abbreviation, t.abbreviation) == record.abbreviation
        ]
    else:
        names = {
            normalized(name)
            for name, external_id in PLAYER_IDS.items()
            if external_id == record.external_id
        }
        if not names:
            return None
        candidates = [
            p for p in db.query(model).all() if normalized(f"{p.first_name} {p.last_name}") in names
        ]
        if candidates and normalized(f"{record.first_name} {record.last_name}") not in names:
            raise ValueError("Reviewed seed name disagrees with MLB identity")
    if len(candidates) > 1:
        raise ValueError("Multiple seed candidates; resolve identity conflict manually")
    return candidates[0] if candidates else None
