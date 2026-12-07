"""Expose the known table, constrained operation and source receipt to an ordinary MCP client."""
import argparse
import json

from fli_demo.section_mcp import serve
from demo.library_transfer.reader.engine import tokens
from demo.library_transfer.verified_table_ops.operation import COMPARE, OP
from . import planning, service

FUNCTIONS = (({"countRows"}, ()), ({"argmin", "argmax"}, ("column", "orderBy")),
             ({"nth"}, ("column", "index")), ({"difference"}, ("column", "rightFilters")),
             (OP - {"countRows", "argmin", "argmax", "nth", "difference"}, ("column",)))


def specification(name, description, properties, required=()):
    return dict(name=name, description=description, inputSchema=dict(
        type="object", properties=properties, required=list(required), additionalProperties=False),
        annotations=dict(readOnlyHint=True, openWorldHint=False))


class DemoServer(service.TableServer):
    def __init__(self, table, title):
        super().__init__(table, range(len(table.head)))
        self.title = title
        self.tools["describe_table"] = None

    def tool_list(self):
        index = {"type": "integer", "minimum": 0, "maximum": len(self.t.head) - 1}
        test = dict(type="object", properties=dict(
            column=index, operator={"type": "string", "enum": sorted(COMPARE)}, value={"type": "string"}),
            required=["column", "operator", "value"], additionalProperties=False)
        filters = {"type": "array", "items": test}
        variants = []
        field_types = {"column": index, "orderBy": index, "index": {"type": "integer", "minimum": 1},
                       "rightFilters": {**filters, "minItems": 1}}
        for ops, fields in FUNCTIONS:
            props = {"op": {"type": "string", "enum": sorted(ops)}, "filters": filters}
            for field in fields:
                props[field] = field_types[field]
            variants.append(dict(type="object", properties=props, required=["op", *fields], additionalProperties=False))
        return [
            specification("describe_table", "Read the original column indices and a short sample of source rows.",
                          {"firstColumn": index}),
            specification("calculate_table", "Calculate on the complete table. Columns are zero-based. Filters "
                          "combine with AND. argmin/argmax return the column for the extreme numeric orderBy. "
                          "nth uses one-based filtered row order. difference subtracts the right matched row "
                          "from the left. Results carry an original-cell receipt.",
                          {"expression": {"oneOf": variants}}, ["expression"]),
            super().tool_list()[1],
        ]

    def call(self, name, args):
        if not isinstance(args, dict):
            raise ValueError("Expected named tool arguments")
        if name == "describe_table":
            start = args.get("firstColumn", 0)
            if set(args) - {"firstColumn"} or type(start) is not int or not 0 <= start < len(self.t.head):
                raise ValueError("firstColumn must identify an original column")
            end = min(start + 8, len(self.t.head))
            sample = []
            for i, row in enumerate(self.t.rows[:2]):
                candidate = sample + [{"row": i + 2, "values": row[start:end]}]
                if tokens(json.dumps(candidate, ensure_ascii=False, separators=(",", ":"))) > 100:
                    break
                sample = candidate
            return dict(title=self.title, sourceRevision=self.t.sha,
                        columns=[{"index": i, "header": self.t.head[i]} for i in range(start, end)],
                        sample=sample,
                        nextColumn=end if end < len(self.t.head) else None)
        if name == "calculate_table":
            p = args.get("expression")
            if set(args) != {"expression"} or not isinstance(p, dict) or not isinstance(p.get("op"), str):
                raise ValueError("Expected one typed expression")
            fields = next((set(fields) for ops, fields in FUNCTIONS if p["op"] in ops), None)
            if fields is None or not fields.issubset(p) or set(p) - fields - {"op", "filters"}:
                raise ValueError("Unexpected arguments for the specified operation")
            for name_of_filters in ("filters", "rightFilters"):
                filters = p.get(name_of_filters, [])
                if not isinstance(filters, list):
                    raise ValueError("Filters must be an array")
                if any(not isinstance(f, dict) or not isinstance(f.get("operator"), str) for f in filters):
                    raise ValueError("Expected a supported filter operator")
        if name == "open_calculation_receipt" and (
                set(args) - {"receipt", "offset"} or not isinstance(args.get("receipt"), str)):
            raise ValueError("Expected a receipt handle and optional offset")
        return super().call(name, args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table_handle", help="A published study handle identifying the active source table")
    options = parser.parse_args()
    question = planning.inventory().get(options.table_handle)
    if question is None:
        parser.error("Unknown table handle")
    serve(DemoServer(planning.table(question), question["title"]))
