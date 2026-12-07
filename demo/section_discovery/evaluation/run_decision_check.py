"""Use the frozen paired-study runner with a prespecified answer-side evidence sufficiency check."""

import run_source_context as study

CHECK = (
    " Before deciding to answer, check each part the user actually requested against the original lines you can "
    "cite. Do those lines explicitly connect the requested entity, condition or time to the value or action you "
    "will give? If an essential connection is still missing and a search remains, use a distinctive term from the "
    "sources to search for that connection. Once the requested parts are supported, answer without another search."
)


if __name__ == "__main__":
    # The shared runner uses this same instruction for generation and exact reconstruction of each decision input.
    study.PROMPT = study.PROMPT + CHECK
    study.main()
