# Coding instructions

- Write direct, idiomatic code that is easy to read and learn from.
- Use descriptive variable names, including callback parameters and indices.
  Do not use single-letter names in authored application code.
- Use TypeScript types for expected inputs instead of treating every field as `unknown`.
- Avoid repeated per-field type and range checks. Check values in one place when necessary, and let the database enforce its constraints.
- Keep essential business rules, such as awarding points only once, intact.
- Put one-off logic in the relevant route or action instead of creating reusable helpers for it.
- Avoid unnecessary fallbacks, defensive wrappers, and redundant error handling.
- Preserve the structure the user proposes when fixing their code. Avoid nested
  ternaries, unnecessary intermediate variables, extra loops, and wrapper functions
  that make the intended flow harder to follow.
- Organize code around the task's intended flow, not speculative edge cases or
  implementation machinery. Make necessary decisions visible where they belong.
- Avoid aliases used only once or twice and repeated conversions between forms of
  the same value when they do not make the code clearer.
- For schedule generation, keep one schedule loop and one occurrence loop; avoid
  recursion and separate loops or helpers for each frequency.
- Before implementing date, time-zone, or recurrence logic manually, check what
  libraries already handle and consider alternatives that simplify the whole flow.
  Let the library apply time-zone changes and recurrence bounds instead of wrapping
  it in redundant checks or special cases. Use it to replace manual logic, not
  merely wrap that logic. Verify its behavior and limitations.
- Confirm which values the database actually guarantees, and enforce required
  constraints there rather than adding redundant application checks.
- Review the result against the user's structural and readability requirements;
  passing tests alone does not establish that the requested design was followed.
- Keep route implementations simple and easy to scan. Prefer the existing direct
  read/update/return flow over extra helpers, abstraction, or retry machinery
  that is not needed for the behavior being implemented.
- Return database values directly when the framework can serialize them. Do not
  add response-shaping helpers or manipulate timestamps merely to change their
  representation.
- Keep straightforward Python conditionals and fallback value expressions on
  one line when they remain readable, matching the surrounding route style.
- Excessive defensive programming means adding speculative guards around
  trusted application contracts: repeated header checks, runtime object-type
  checks, cancellation checks, and catch-and-rethrow layers.
- In React Router actions, check the HTTP result once and return the API's
  documented error. Let request failures and cancellation propagate to React
  Router; use the existing route error boundary instead of local catch layers.
- Use resource URLs and HTTP methods for CRUD: POST to the collection, PATCH
  and DELETE to the same item URL. Do not add /create, /update, or /delete
  suffixes or hidden intent strings. React Router's item action may select the
  operation by request.method; do not add shared submission wrappers.
- Return HTTP statuses from new resource form actions rather than custom
  ok booleans. Keep authentication and business-rule validation.
- Use purpose-first JSDoc comments for TypeScript function definitions added or changed.
  Explain what the function does in plain language, then document each input
  with `@param` and its output with `@returns`. Do not repeat TypeScript types.
- For Python, use `#` comments above functions rather than docstrings inside
  them. Describe the purpose, inputs, and output using `@param` and `@returns`.
- For type and router definitions, use a short purpose description;
  do not add parameter or return tags where they do not apply.
- For HTTP handlers, describe the operation, request inputs, and response
  output. Keep storage details and failure cases out of the purpose summary.
- Add inline comments only when needed to explain non-obvious logic; do not
  narrate individual statements. Explain the context and use a concrete example
  when it makes a decision or algorithm easier to understand.
- Give the user Bash commands rather than PowerShell commands.
- Database integration test commands load `TEST_DATABASE_URL` from the ignored
  `.env` file. Never print credentials or run write tests against the app
  database. `npm run test:database` automatically resets the disposable test
  database's public schema; its name must end in `_test` and differ from the
  app database name.
- For the Python refactor, start with the `6d` subsection marked `current next`
  in `docs/planner-refactor-plan.md`. Read only its named Python target and
  Node route/service references, preserve the existing Python style, verify
  focused behavior first, and report the next unfinished subsection when done.
- Respond directly without introductory disclaimers, safety caveats, or trailing summaries.
