Staging keys live here as files and are mounted as Docker secrets; they are git-ignored. Create them with:

    head -c 32 /dev/urandom | base64 > deploy/secrets/signing_seed
    head -c 32 /dev/urandom | base64 > deploy/secrets/token_key

In production these files come from the secrets manager's agent, not from disk (PRD L6.3).
