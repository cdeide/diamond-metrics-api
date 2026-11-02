"""Match existing seed records to verified MLB identities and validate image URLs.

Run `python -m app.sync_assets` to preview; add --apply to save.
Images remain hosted on MLB's CDN. No roster or statistical data is changed.
"""
import argparse
import json
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from urllib.request import urlopen

from app.database import SessionLocal
from app.models import *  # Register ORM relationships.
from app.models.player import Player
from app.models.team import Team

# Reviewed against MLB's people search, including position to disambiguate names.
PLAYER_IDS = {'Aaron Judge': 592450, 'Mookie Betts': 605141,
              'Julio Rodriguez': 677594, 'Gerrit Cole': 543037,
              'Justin Verlander': 434378, 'Luis Castillo': 622491}
TEAM_ALIASES = {'OAK': 'ATH', 'ARI': 'AZ'}


def normalized(name):
    return ''.join(c for c in unicodedata.normalize('NFKD', name) if not unicodedata.combining(c)).casefold()


def get_json(url):
    with urlopen(url, timeout=30) as response:
        return json.load(response)


def verify_image(url):
    with urlopen(url, timeout=30) as response:
        if not response.headers.get('Content-Type', '').startswith('image/'):
            raise ValueError(f'Not an image: {url}')
        if not response.read():
            raise ValueError(f'Empty image: {url}')


def sync(apply=False):
    teams = get_json('https://statsapi.mlb.com/api/v1/teams?sportId=1')['teams']
    team_index = {team['abbreviation']: team for team in teams}
    people = get_json('https://statsapi.mlb.com/api/v1/people?personIds=' + ','.join(map(str, PLAYER_IDS.values())))['people']
    person_index = {person['id']: person for person in people}
    updates = []
    with SessionLocal() as db:
        for team in db.query(Team).all():
            match = team_index.get(TEAM_ALIASES.get(team.abbreviation, team.abbreviation))
            if not match:
                print(f'SKIP unmatched team: {team.abbreviation}')
                continue
            url = f"https://www.mlbstatic.com/team-logos/{match['id']}.svg"
            updates.append((team, match['id'], 'logo_url', url))
        for player in db.query(Player).all():
            name = f'{player.first_name} {player.last_name}'
            mlb_id = player.mlb_id or PLAYER_IDS.get(name)
            person = person_index.get(mlb_id)
            if not person or normalized(person['fullName']) != normalized(name):
                print(f'SKIP unmatched player: {name}')
                continue
            url = f'https://img.mlbstatic.com/mlb-photos/image/upload/w_640,f_png/v1/people/{mlb_id}/headshot/silo/current'
            updates.append((player, mlb_id, 'photo_url', url))
        # Validate every image before changing any database rows.
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(verify_image, [row[3] for row in updates]))
        for record, mlb_id, field, url in updates:
            if record.mlb_id is not None and record.mlb_id != mlb_id:
                raise ValueError('Existing MLB identity conflicts with mapping')
            record.mlb_id = mlb_id
            # Preserve any curated image that is already present.
            if not getattr(record, field):
                setattr(record, field, url)
            print(f'{record.__class__.__name__} {mlb_id}: {getattr(record, field)}')
        if apply:
            db.commit()
        print(f'{"Saved" if apply else "Previewed"} {len(updates)} verified asset mappings.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    sync(parser.parse_args().apply)
