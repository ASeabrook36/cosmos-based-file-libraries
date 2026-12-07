"""Coalesce only byte-for-byte contiguous source ranges, in first-hit order."""

from collections import defaultdict

from demo.library_transfer.reader.engine import tokens


def render(pages, blocks):
    parts = []
    for i, block in enumerate(blocks, 1):
        doc = block[0][0]
        assert all(d == doc for d, _, _ in block)
        text = "\n".join(pages[d]["text"][a:b] for d, a, b in block)
        parts.append(f"[S{i}] {pages[doc]['title']}\n{text}")
    return "\n\n".join(parts)


def components(blocks):
    by_doc = defaultdict(list)
    for i, block in enumerate(blocks):
        for doc, lo, hi in block:
            assert lo < hi
            by_doc[doc].append((lo, hi, i))
    result = []
    for doc, locations in sorted(by_doc.items()):
        current = None
        for lo, hi, i in sorted(locations):
            if current and lo < current[2]:
                raise ValueError("The selected source contains duplicate character ranges.")
            if current and lo == current[2]:
                current[2] = hi
                current[3].add(i)
            else:
                current = [doc, lo, hi, {i}]
                result.append(current)
    return result


def joined(pages, blocks):
    source = components(blocks)
    members = defaultdict(list)
    for j, (_, _, _, owners) in enumerate(source):
        for i in owners:
            members[i].append(j)
    replace, used = {}, set()
    for doc, lo, hi, owners in source:
        if len(owners) > 1 and all(len(members[i]) == 1 for i in owners):
            replace[min(owners)] = [[doc, lo, hi]]
            used.update(owners)
    candidate = [replace[i] if i in replace else b for i, b in enumerate(blocks) if i in replace or i not in used]
    assert [c[:3] for c in components(candidate)] == [c[:3] for c in source]
    original = render(pages, blocks)
    proposed = render(pages, candidate) if replace else original
    if tokens(proposed) > tokens(original):
        return blocks, original, original
    return candidate, original, proposed
