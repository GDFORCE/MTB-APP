# Optimize full-text mode with prompt caching

> Saved unchanged as supplied on 27 November 2026. It amends design revision 3; the response is
> [design revision 3.1](protocol-v3-condition-inventory-design-2026-11-27.md). Saving it does not authorize
> implementation beyond what is approved, paid AI calls, deployment or data migration.

Since we can use prompt caching, please optimize the full-text mode to cache the complete protocol and common instructions. Keep the section-specific extraction instructions at the end of each request so the shared prefix remains identical.

Record actual cached tokens, uncached tokens, cache-write charges, output tokens and total API cost.

Do not treat 100k tokens as a permanent threshold. Make it configurable and evaluate whether full-text mode with caching can also work accurately and economically for larger protocols such as ARENA.

Our preference is to retain complete protocol context wherever practical, avoiding retrieval-related omissions and unnecessary architectural complexity.

Keep the scope limited to section-wise condition identification.
