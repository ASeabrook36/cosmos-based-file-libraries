"""Publish the prerecorded native and direct-source decisions side by side without rerunning inference."""

from demo.library_transfer.eval import study

from . import direct_study, native


def publish():
    direct = study.read(direct_study.OUT / "results.json")
    baseline = study.read(native.OUT / "results.json")
    decisions = {(r["id"], r["tier"], r["arm"]): r for r in study.read(native.OUT / "answers.json")}
    q = {r["id"]: r for r in native.select()}
    rows = [
        "| Model | Path | Native calls per question | Correct value | Fully supported | Confident wrong value | Model evidence tokens | Mean provider input | Median seconds |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    lookup = {(r["id"], r["tier"], r["arm"]): r for r in baseline["rows"]}
    for tier in ("luna", "sol"):
        for arm, label in (
            ("ordinary900", "Passages 900"),
            ("ordinary5000", "Passages 5,000"),
            ("typed", "Plan, calculate, answer"),
        ):
            g = baseline["groups"][tier + "/" + arm]
            misses = sum(
                decisions[uid, tier, arm]["decision"]["status"] == "answer" and not lookup[uid, tier, arm]["exact"]
                for uid in q
            )
            rows.append(
                f"| {tier.title()} | {label} | {2 if arm == 'typed' else 1} | {g['exact']}/24 | "
                f"{g['supported']}/24 | {misses}/24 | {g['source']:.0f} | {g['providerInput']:.0f} | {g['medianSeconds']:.1f} |"
            )
        g = direct["groups"][tier]
        rows.append(
            f"| {tier.title()} | Return verified scalar directly | {(48 - g['direct']) / 24:.2f} | "
            f"{g['exact']}/24 | {g['supported']}/24 | {g['confidentWrong']}/24 | {g['meanModelEvidence']:.0f} | "
            f"{g['meanProviderInput']:.0f} | {g['medianSeconds']:.1f} |"
        )
    pooled = direct["groups"]["both"]

    def difference(label, item):
        delta = pooled["ordinary5000"][item]
        return f"{abs(delta):,.1f} {label} {'less' if delta > 0 else 'more'}"

    text = [
        "# Returning the verified calculation directly",
        f"On 24 larger source-table questions answered by two native model tiers, the direct response path delivered {pooled['supported']}/48 fully supported values. "
        f"The ordinary 5,000-token reader delivered {baseline['groups']['pooled/ordinary5000']['supported']}/48, and the two-turn calculation reader delivered "
        f"{baseline['groups']['pooled/typed']['supported']}/48. The same questions and real provider turns underlie all four conditions.",
        "\n".join(rows),
        "A model sees the known table, schema and sample, then chooses a source operation. For a complete scalar count, distinct count, sum, average, minimum or maximum, "
        "the client can show the service’s interpreted expression, precise result and verified source receipt immediately. Other choices go to the original 900-token reader "
        "and incur both the planning and fallback answer calls. A caller must actually want a scalar response. "
        "The ordinary readers were given the source row count and authentic hit/neighbor text. No benchmark query is consulted by either path.",
        f"The direct path used {difference('provider input tokens', 'meanProviderInputSaving')} and {difference('seconds', 'meanSecondsSaving')} per question on average than a single ordinary 5,000-token response in this recorded sample. "
        f"Its compact user-facing terminal response averaged {pooled['meanClientTokens']:.0f} serialized tokens. These are separate from the evidence seen by the model. "
        "Provider totals charge all actual accepted attempts and retained exclusions. The plan and fallback receipts are real. The direct endpoint was executed offline from the issued plan over the original database, so the latency figure combines measured components, not a second live user-interface trial.",
        f"The two tiers issued {pooled['direct']}/48 immediately usable complete scalar expressions. The direct path produced {pooled['confidentWrong']}/48 confident wrong values and "
        f"{pooled['confidentUnsupported']}/48 confident values without verified agreement to the public operation. A source receipt proves that the displayed expression was applied completely. "
        "It does not establish whether the model chose the right expression. The public question cohort was selected for known-table scalar aggregates, and only one large case came from the separate published test split.",
        "[Per-question direct routing and costs](sql-direct-result/results.json) · [Observed two-turn and ordinary answers](sql-large-table-native/results.json) · [Runnable local renderer](../../demo/library_transfer/sql_table_transfer/README.md) · [Prospective decision rule](../../demo/library_transfer/sql_table_transfer/direct_protocol.md)",
    ]
    target = study.RECORDS / "sql-direct-result.md"
    body = "\n\n".join(text) + "\n"
    if target.exists():
        assert target.read_text() == body
    else:
        target.write_text(body)
    print(target)


if __name__ == "__main__":
    publish()
