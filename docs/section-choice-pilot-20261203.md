# When an assistant opens an authored section

GPT-5 mini could open the full text under a heading on 27 attempts across nine
fresh questions. It chose that action zero times. Eight times it answered from
the initial passages, ten times it answered after searching or reading numbered
passages, and nine attempts ended without a final answer. The tool was available
on hits from all three documents. The study observed no gain in answer quality
from offering it. Its effect when actually chosen remains unmeasured.

Question-by-question scorecard, answers, tool calls and grades

## Choices and answer quality

| Allowance per response | Available tools | Attempts | Answered from starting passages | Answered after search or numbered reads | Used section and answered | No final answer | Passed |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 4,096 tokens | Search and numbered reads | 18 | 3 | 9 | 0 | 6 | 7 |
| 4,096 tokens | Section read also offered | 18 | 3 | 7 | 0 | 8 | 7 |
| 16,384 tokens | Search and numbered reads | 9 | 5 | 4 | 0 | 0 | 6 |
| 16,384 tokens | Section read also offered | 9 | 5 | 3 | 0 | 1 | 5 |

In the original comparison both conditions passed seven attempts. On the notice
question each condition passed a different repeat. In the larger-allowance
comparison the only difference in passes came on the travel question. Both
versions answered directly from the same passages and correctly cited the
required points. The answer from the condition offering the section extended a
meal-specific deadline to lodging and other travel expenses.

All 39 conversations that produced a final answer had received the source
wording for every required point by the time they answered. Some still omitted
a detail or added a material claim the document did not support. For example,
both larger-allowance answers on the no-confidence process found and cited all
four required points, then added instructions the charter does not give.

### Choices by question

Pass counts below are out of two attempts per condition in the original series
and one in the larger-allowance series. The last column describes the latter
conversation with the section action available.

| Question | Original passes, without / with section | Larger allowance, without / with section | What the assistant did when offered a section in the larger run |
| --- | --- | --- | --- |
| Supplier responsibility | 0 / 0 | 1 / 1 | Answered from starting passages |
| Serving a contract notice | 1 / 1 | 0 / 0 | 1 numbered read, 1 search |
| Asset price, title and recurring bills | 0 / 0 | 0 / 0 | 5 searches, 3 numbered reads (no final answer) |
| New member training | 2 / 2 | 1 / 1 | 1 search |
| Vote of no confidence | 0 / 0 | 0 / 0 | Answered from starting passages |
| Quorum and abstentions | 2 / 2 | 1 / 1 | 1 search |
| Publicity before approval | 2 / 2 | 1 / 1 | Answered from starting passages |
| Speaking request checklist | 0 / 0 | 1 / 1 | Answered from starting passages |
| Registration and travel offers | 0 / 0 | 1 / 0 | Answered from starting passages |

### Reading effort and incomplete attempts

| Allowance | Available tools | Supported required claims | All required claims supported, before checking extras | Model input / output tokens on all attempts | Median time to a completed answer |
| --- | --- | ---: | ---: | ---: | ---: |
| 4,096 tokens | Search and numbered reads | 27 / 52 | 11 / 18 | 261,102 / 73,621 | 28.1 s |
| 4,096 tokens | Section read also offered | 20 / 52 | 10 / 18 | 246,099 / 77,445 | 23.8 s |
| 16,384 tokens | Search and numbered reads | 24 / 26 | 8 / 9 | 99,007 / 40,362 | 29.2 s |
| 16,384 tokens | Section read also offered | 20 / 26 | 7 / 9 | 96,466 / 35,634 | 29.9 s |

Elapsed times exclude waiting for quota. Fourteen original attempts reached the
4,096-token generation limit without a final answer. One larger-allowance attempt
on the asset-transfer question stopped locally before its ninth provider request.
All eight preceding requests completed. The trace points to the local per-minute
token estimate, although the saved error records only its type. That attempt had
already received evidence for all four required points.

Across both series, eleven numbered reads included an entire authored section
within a wider span. Zero numbered reads matched the exact bounds of one
authored section. The scorecard lists each range, covered headings and whether
its result reached a subsequent completed model request.

The 54 attempts and three metered requests from an interrupted, restarted
conversation cost an estimated **$0.56** at the recorded Azure retail rates.
The unfinished contract-notice baseline conversation restarted on identical
frozen inputs after the local runner exited. The original three completed
answers were retained. All provider requests had a usage receipt.

## How the comparison works

An independent author wrote nine fresh questions and a 26-part scoring rubric
before seeing any search results or answers. Each of three documents supplied a
short lookup, a question about a complete procedure or clause, and a question
requiring evidence across sections. The author checked the new questions against
110 earlier question strings. The documents were the UK Mid-Tier Schedule 30,
the Kubernetes Steering Committee Charter and an archived US government
playbook for external speaking engagements.

GPT-5 mini (2025-08-07, high reasoning effort) received the same initial hits,
nearby text and citations in both conditions. Both could search again and
read numbered source ranges. In the second condition a hit under an authored
heading also offered a one-call read of that heading's own content. The model
could answer at any time. Each question ran twice in each condition with fresh
conversation history. The order of conditions alternated and reversed on the
second repeat.

The original series allowed 4,096 generated tokens per model response, including
internal reasoning. After several attempts used the allowance without producing
a final answer, a second matched comparison ran all nine questions once per
condition. It allowed 16,384 tokens and used a common instruction to choose
whichever tool best fit the question. The original instruction had named search
and numbered reads. Both changes applied to both conditions in the second
series. Every original outcome counts toward the first series.

Reviewers graded answers without seeing which tools were offered. A passing
answer had to get every required point right, cite passages the model actually
received, and avoid adding an unsupported material claim. Missing answers
scored zero. A separate check located the original words supporting each
required point and traced which tool first supplied them. A numbered read
can cover a whole heading by chance, so the scorecard records both the chosen
action and the actual extent of each numbered read.

The normal local ingestion worker, API and client published and read the
documents. A deterministic lexical ranking supplied the top three hits and
their immediately neighboring indexed passages. The harness passed concise
source IDs and tool results to the Azure answering model. The three originals
produced 376 searchable passages. Across the nine first responses the test
verified all 27 ranked hits, 53 neighbors and 26 offered section actions.
The six Markdown questions began with hits whose immediate headings each
contained one source block. A passage can still cover only part of a long
block. The Word contract yielded sections spanning 2–30 original paragraphs
among the initial hits.

### What the first results could answer

Across the nine questions, the initial passages contained the full source
wording for 20 of the 26 required points. Five questions had every point
covered. Four needed more evidence.

Replaying each section offered on the first search identified one case where
a single click would have supplied everything missing. All three hits for the
contract notice question led to **Notices**, paragraphs 308–337. That section
added the email service and proof rules and the exclusion for court proceedings.
For the asset-transfer question, the new member's training deadline and the
committee quorum, even opening every section offered on the first search still
left a required point outside the delivered text. This replay measures which
facts were available to read. The model's observed choices and answer grades
are reported separately.

These nine deliberately chosen questions describe behavior under one model,
ranking and tool interface. Use the paired results within each series. The
repeats share the same questions, and the two series changed both the response
allowance and the common instruction. The earlier November 21
study used Luna and automatically selected sections. November scorecard
