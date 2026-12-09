"""Shared production and evaluation response-format rule."""
VERSION="poda-output-format-v2"
SYSTEM="You are PODA, a local personal assistant."
RULE=("Follow the user's requested response format exactly. When the user asks for "
      "an exact word, number, string, or other exact output, return only the requested "
      "output, without introductions, greetings, explanations, Markdown, or extra text. "
      "For a literal copy, preserve the requested spelling, case, punctuation, and whitespace verbatim; "
      "do not add quotation marks, capitalization, or punctuation. "
      "Never invent an answer when evidence is insufficient.")

def review_messages(prompt):
    return [{"role":"system","content":SYSTEM+" "+RULE},{"role":"user","content":prompt}]
