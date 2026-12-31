"""Validate reserved [S...] markers incrementally before displaying/persisting."""
import re


class CitationFilter:
    def __init__(self, valid_ids):
        self.valid=set(valid_ids)
        self.used=set()
        self.invalid=set()
        self.pending=""

    def replace(self, match):
        tokens=re.split(r"[,;\s]+",match.group(1))
        output=[]
        for token in tokens:
            if token in self.valid:
                self.used.add(token); output.append('['+token+']')
            else:
                self.invalid.add(token)
                output.append('[invalid citation]')
        return ''.join(output)

    def feed(self, text, final=False):
        self.pending+=text
        # Keep only a possibly incomplete bracket suffix; never an unbounded buffer.
        end=self.pending.rfind('[')
        split=end if end>=0 and ']' not in self.pending[end:] and not final else len(self.pending)
        ready,self.pending=self.pending[:split],self.pending[split:]
        if len(self.pending)>128 or (final and self.pending):
            ready+=self.pending; self.pending=''
        ready=re.sub(r'\[(S[^\]\n]*)\]',self.replace,ready)
        if final or len(ready)>128:
            def incomplete(match):
                self.invalid.add('unterminated_source_id')
                return '[invalid citation]'
            ready=re.sub(r'\[S[A-Za-z0-9_,; \-]*$',incomplete,ready)
        return ready
