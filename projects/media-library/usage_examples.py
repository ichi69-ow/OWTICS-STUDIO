"""Check the proposed counting rules with invented timelines, in memory."""
from dataclasses import dataclass
from hashlib import sha256
import json


@dataclass(frozen=True)
class Placement:
    asset: str
    editorial_group: str
    destination: tuple[int, int]
    source: tuple[int, int]
    enabled: bool = True


latest_observation = {}
confirmed = {}


def sync(work, revision, rows, final=False):
    latest_observation[work] = (revision, tuple(rows))
    if final:
        confirmed[work] = latest_observation[work]


def count(asset):
    works = 0
    appearances = 0
    for revision, rows in confirmed.values():
        active = {row for row in rows if row.enabled and row.asset == asset}
        groups = {row.editorial_group for row in active}
        if groups:
            works += 1
        for group in groups:
            previous = None
            for row in sorted((r for r in active if r.editorial_group == group),
                              key=lambda r: (r.destination, r.source)):
                if not (previous and previous.destination[1] == row.destination[0]
                        and previous.source[1] == row.source[0]):
                    appearances += 1
                previous = row
    return [works, appearances]


sound = 'sample'
first = Placement(sound, 'one', (0, 12), (0, 12))
split = Placement(sound, 'one', (12, 24), (12, 24))
repeat = Placement(sound, 'two', (40, 64), (0, 24))
muted = Placement(sound, 'three', (70, 94), (0, 24), False)
results = {}


def expect(case, target):
    actual = count(sound)
    assert actual == target, (case, actual, target)
    results[case] = actual


sync('short-A', 'rough', [first, repeat])
expect('working_timeline', [0, 0])
sync('short-A', 'final-1', [first, first, split, repeat, muted], True)
expect('final_linked_split_repeat_disabled', [1, 2])
sync('short-A', 'final-1', [first, first, split, repeat, muted], True)
expect('same_revision_again', [1, 2])
sync('short-B', 'final-1', [first], True)
expect('another_work', [2, 3])
sync('short-A', 'rough-2', [])
expect('new_draft_preserves_confirmed', [2, 3])
sync('short-A', 'final-2', [first], True)
expect('superseding_revision', [2, 2])
sync('short-B', 'final-2', [], True)
expect('removed_in_confirmed_revision', [1, 1])
paths = {'one/hit.wav': b'audio A', 'two/hit.wav': b'audio B',
         'three/renamed.wav': b'audio A'}
digests = {k: sha256(v).hexdigest() for k,v in paths.items()}
assert len(set(digests.values())) == 2
print(json.dumps(dict(usage=results, paths=len(paths), distinct_blobs=len(set(digests.values())))))
