# Keep following sentences out of email addresses

Video review exposed an actual spoken-contact formatting error. The labelled phone sample contains `Email ananya@example.com. Please have a human review the scope with me.` The ordinary extractor found the correct address, but the voice formatter then removed all whitespace from the whole answer and overwrote it with an invalidly extended value.

The formatter now rejects sentence-ending punctuation followed by more prose and refuses to join adjacent words into a domain suffix. The existing literal-address extraction remains intact with its exact evidence quote. Explicit spoken separators such as `at`, `dot` and `underscore`, and spacing around address symbols, remain supported. Unclear mixed speech stays missing rather than being guessed.

Seven regression cases cover trailing prose, a one-word closing, spoken trailing text, a confirmed literal email in a longer response, and supported spaced symbols. The full suite passes **216 tests**; see [JUnit report](screenshots/v4/email-prose-backend.xml). The video voice chapter was recorded again using the corrected backend and asserts the saved demo enquiry's email is exactly `ananya@example.com`. Existing customer records were not rewritten.
