# Talent Market Scout · Design notes

## Architecture

A hiring manager needs to know what the evidence covers. Scout keeps the search, the evidence and the interpretation separate. A typed LangGraph state holds the original and resolved requests, source and reference date, questions and answers, plan, search attempts, postings, evidence, warnings and final brief. Keeping the original request makes a changed title or location visible in the audit trail.

The first conditional edge decides whether to ask for clarification, review a plan or search. The second decides whether to broaden the search. The model can choose title variants through a bound LangChain tool. The tool fixes location, time window and work preferences. The graph stops after three rounds even if results are sparse.

LangGraph sends groups of 24 postings to analysis workers. Each worker returns evidence indexed to source rows. Additive reducers combine the results. Python then calculates employer counts, recency, annual pay quartiles and skill frequencies. This avoids averaging batch medians or asking a model to invent missing numbers. One Pydantic object drives the web view and both exports.

## Human decisions

“Engineer, New York” leaves the discipline open. The clarification node calls `interrupt()` before fetching. A memory checkpointer preserves the thread, and the server checks the pause token before invoking `Command(resume=...)`. Reassessment can ask again if the answer is vague. A second, optional pause lets the user edit the search plan. Both pauses happen before external job searches.

## Where the brief can mislead

The sample search for Product Manager in San Francisco found 34 ads, 21 from one employer. The resulting pay band is sensitive to that employer’s levels and geographic tiers. Scout flags the concentration and limits confidence. The seven-board snapshot is particularly weak outside US technology hiring. A failed source or an empty result cannot establish low demand.

A skill mention can describe the employer’s product instead of a candidate requirement. A partial salary counts toward disclosure but cannot support a midpoint. Even a well-supported outlook measures competing advertisements. The search has no direct observation of qualified applicants.

## Next steps

First, label a diverse set of postings with recruiters and measure title relevance and skill precision. Next, compare outlook classifications with observed time to fill and applicant volume. Before hosting for multiple teams, add authenticated access, persistent thread storage with expiry, per-user API budgets and a background queue.
