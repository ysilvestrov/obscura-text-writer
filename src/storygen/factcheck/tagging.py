"""FACT-CHECK: entities of the records and the merging of their names."""
from .models import Record, Tag, answer_list
from .prompts import CATEGORY_NAMES

TAG_BATCH = 100
RECORDS_LABEL = {'en': 'Records:', 'uk': 'Записи:'}
NAMES_LABEL = {'en': 'Names:', 'uk': 'Імена:'}
BAD_TAGS = 'Розмітка фактів не відповідає схемі або пакету'
BAD_CANON = 'Зведення імен не відповідає схемі або списку імен'


def tag_user(records: list[Record], language: str) -> str:
    return RECORDS_LABEL[language] + '\n' + '\n'.join(f'{r.id}: {r.line}' for r in records)


def parse_tags(raw: str, ids: list[str]) -> dict[str, Tag]:
    """Every id of the batch exactly once, a known category; names stripped, empty ones dropped."""
    out = {}
    for item in answer_list(raw, 'labels'):
        id, names, category = item.get('id'), item.get('entities'), item.get('category')
        if (id not in ids or id in out or category not in CATEGORY_NAMES or not isinstance(names, list)
                or not all(isinstance(name, str) for name in names)):
            raise ValueError(BAD_TAGS)
        out[id] = Tag(tuple(sorted({name.strip() for name in names if name.strip()})), category)
    if len(out) != len(ids):
        raise ValueError(BAD_TAGS)
    return out


def with_owners(tags: dict[str, Tag], owners: dict[str, str]) -> dict[str, Tag]:
    """FACT-CHECK-S13: the hero of a constant field is an entity of it whatever the model named. An untagged record stays so."""
    return {id: Tag(tuple(sorted({*tag.entities, owners[id]})), tag.category) if id in owners else tag for id, tag in tags.items()}


def canon_user(names: list[str], language: str) -> str:
    return NAMES_LABEL[language] + '\n' + '\n'.join(sorted(set(names)))


def parse_canon(raw: str, names: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for group in answer_list(raw, 'groups'):
        canonical, members = group.get('canonical'), group.get('names')
        if not isinstance(canonical, str) or not canonical.strip() or not isinstance(members, list):
            raise ValueError(BAD_CANON)
        for name in members:
            if not isinstance(name, str) or name not in names or name in out:
                raise ValueError(BAD_CANON)
            out[name] = canonical
    return {name: out.get(name, name) for name in names}  # a name left out is an entity of its own
