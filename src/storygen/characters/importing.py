"""Lossless Markdown character sections to initial authoring payloads."""
import re

CONTAINERS={'персонажі','персонажи','characters','картки персонажів','описи персонажів'}
# CHARACTER-IMPORT: a heading under a name that tells when the details below it are true.
CATEGORIES={'позачасове':'timeless','позачасові відомості':'timeless','timeless':'timeless','timeless details':'timeless',
    'на початок книги':'book_start','станом на початок книги':'book_start',
    'at the start of the book':'book_start','as of the beginning of the book':'book_start'}
HEADING=re.compile(r'(?m)^[ \t]*(#{1,6})[ \t]+([^\r\n]+)(?:\r?\n|$)')


def heading_name(raw):
    return re.sub(r'[ \t]+#+[ \t]*$','',raw).replace('**','').replace('__','').strip().rstrip(':').strip()


def _parts(text,start,end,inner):
    """(availability, text) of each part that is not empty, in the order of the file; before the first category heading
    the description tells the start of the book."""
    marks=[(h,CATEGORIES[heading_name(h[2]).casefold()]) for h in inner if heading_name(h[2]).casefold() in CATEGORIES]
    starts=[(start,'book_start'),*((h.end(),availability) for h,availability in marks)]
    ends=[*(h.start() for h,_ in marks),end]
    parts=[(availability,text[begin:stop].strip()) for (begin,availability),stop in zip(starts,ends)]
    return [(availability,body) for availability,body in parts if body]


def cards_from_markdown(text,source_version_id):
    headings=list(HEADING.finditer(text))
    candidates=[h for h in headings if heading_name(h[2]).casefold() not in CONTAINERS]
    if not candidates:return [],[]
    level=min(len(h[1]) for h in candidates)
    cards=[];warnings=[]
    for index,heading in enumerate(headings):
        name=heading_name(heading[2])
        if len(heading[1])!=level or not name or name.casefold() in CONTAINERS:continue
        next_index=next((i for i in range(index+1,len(headings)) if len(headings[i][1])<=level),len(headings))
        following=headings[next_index].start() if next_index<len(headings) else len(text)
        parts=_parts(text,heading.end(),following,headings[index+1:next_index])
        if not parts:continue
        cards.append({'id':None,'schema_version':2,'name':name,'entries':[{
            'id':None,'text':body,'availability':availability,'available_from_scene_id':None,
            'origin':'imported','sources':[{'version_id':source_version_id,'quote':body}]} for availability,body in parts]})
        if name.casefold() in CATEGORIES:
            warnings.append(f'Заголовок «{name}» стоїть на рівні імен, тому став окремою карткою. Якщо це категорія, зробіть його підзаголовком під іменем героя.')
        if re.search('[A-Za-z]',name) and re.search('[А-Яа-яІіЇїЄєҐґ]',name):
            warnings.append(f'Ім’я «{name[:120]}» містить латинські й кириличні літери; перевірте написання для точного зіставлення зі сценами.')
    return cards,warnings
