# tests.yml: automatic tests on GitHub

`tests.yml` tells GitHub what to do after every push:

1. Start a fresh Linux computer
2. Start an empty Postgres with pgvector on it
3. Install `requirements.txt`
4. Run all tests

You see the result as a green tick or a red cross in the **Actions** tab. This is called **CI**, continuous integration.

**Why it matters:** it proves that the project works on a computer that isn't yours, and visitors to your repo see that the tests pass. It needs no Groq key and no Ollama, because the tests use fakes. The database password in the file is only for that throwaway computer.

## Switch it on

GitHub only runs files in `.github/workflows/`. This folder is just storage. Run once from the project folder:

```powershell
mkdir .github\workflows -Force
Copy-Item docs\github-actions\tests.yml .github\workflows\tests.yml
git add -A
git commit -m "Run tests on every push"
git push
```

If you change the file later, change the one in `.github/workflows/`.
