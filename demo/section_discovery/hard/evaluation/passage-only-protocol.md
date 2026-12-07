# Literal passage-only comparison

The historical passage baseline can read the section behind a passage. The completed primary traces show that it often exercised this ability. A separate control is required to answer the narrower question of what happens when the assistant can only search and read passage hits.

Reuse the frozen 24 questions, 15 documents, source parser, 1,250-character target for passage windows, index, top three opening hits, three follow-up requests, model and blind scoring. Return original passage text and exact citations as before. The new assistant can request only another passage search or a final answer. No section read or section discovery tool is available. Original heading-path metadata already carried by the common passage index stays available. Verify the full initial packet and the model's advertised actions. Keep both repetitions for all 24 questions.

Compare the 48 new trials with the earlier 48 using the same passages plus optional section reads, then with the 48 using passage hits, reads and searchable section headings. Compute paired changes for unsupported, corrected and regressed answers. Check the same independent answer-key sensitivity. This is a supplementary sequential run on questions already used; prompts see no prior answers. Timing across different execution blocks is descriptive.
