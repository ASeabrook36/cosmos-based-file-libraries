"""Complete the sealed second standalone source-bundle trial if its original-source gate passes."""

from . import first_panel_source_results, fresh_source_u1, source_clustered, study
from .compact_finish import wait_for

if __name__ == "__main__":
    gate = source_clustered.bundle_gate()
    if gate["eligible"]:
        fresh_source_u1.finish("u2-bundle", 3)
        wait_for(study.root_for("raw-u2") / "reviews.json")
        first_panel_source_results.report("u2-bundle")
        source_clustered.calculate("u2-bundle")
