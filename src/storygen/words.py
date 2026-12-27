"""What a word of a text is, for telling the author's words from the model's (R16-META-S05, EDIT-SENTENCE-GROUPS-S07)."""
import re

# Letters and digits, with an apostrophe inside (as rewrite_diff tokenizes). Case is kept: «Анна» ≠ «анна».
WORD = re.compile(r"\w+(?:[’']\w+)*")
