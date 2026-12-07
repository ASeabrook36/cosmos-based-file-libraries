import sqlite3

import numpy as np

from demo.library_transfer.reader.engine import terms


class Index:
    def __init__(self, texts, _):
        self.size = len(texts)
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE VIRTUAL TABLE item USING fts5(body, tokenize='porter unicode61')")
        self.db.executemany("INSERT INTO item(rowid,body) VALUES (?,?)", enumerate(texts, 1))

    def scores(self, question, _):
        out = np.zeros(self.size)
        words = terms(question)[:64]
        if words:
            expression = " OR ".join('"' + w + '"' for w in words)
            for i, score in self.db.execute("SELECT rowid, bm25(item) FROM item WHERE item MATCH ?", (expression,)):
                out[i - 1] = -score
        return out
