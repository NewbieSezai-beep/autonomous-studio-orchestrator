# Publish Checklist

Before publishing:

- License selected: MIT. `LICENSE` is included.
- Configure repository-local git identity if needed:
  - `git config user.name "Your Name"`
  - `git config user.email "your-github-noreply-email"`
- Run `python -m unittest discover -s tests`.
- Run a final secret/path scan:
  - `rg -n '(/home/|\\.openclaw|ghp_|sk-|AKIA|BEGIN (RSA|OPENSSH|PRIVATE))' .`
- Review `README.md`, `SECURITY.md`, and `.env.example`.
- Create the GitHub repository.
- Add the remote and push:
  - `git remote add origin git@github.com:<owner>/<repo>.git`
  - `git push -u origin main`

Do not publish runtime queues, generated media, browser profiles, logs, SQLite databases, or real `.env` files.
