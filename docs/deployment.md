# Deployment

Pushing to `main` builds and deploys the bot through `.github/workflows/deploy.yml`.


```
push to main
     ↓
   docker
     ↓
  ┌──┴───────────┐
update-infra    deploy
```

## 1. GitHub Actions pipeline
Workflow file: `.github/workflows/deploy.yml`

The pipeline performs these tasks:

- Checks out the source code
- Builds the Docker image
- Pushes the image to Docker Hub
- Updates the image tag in the `infra` repo
- Copies the code to the server
- Installs dependencies and restarts the bot

## 2. Execution flow

### Step 1: Code reaches the `main`
A pull request is merged  , or the code is pushed to `main`

### Step 2: Build and push the new image
The `docker` job pushes `shreyashsri/whatsapp-bot` to Docker Hub,
tagged `latest` and with the commit ID.

### Step 3: Update the Kubernetes manifest 
The `update-infra` job sets the new tag in
`argocd/whatsapp-bot/statefulset.yaml` in `pointblank-club/infra`.

### Step 4: Update the server
The deploy job copies the code over SSH, installs requirements and runs `npx pm2 restart whatsapp-bot`.

Steps 3 and 4 run in parallel, after Step 2 succeeds.


## 3. Verification
- **Actions** tab: check that all three jobs passed.
- **Actions → Diagnose Bot → Run workflow:** shows the server's
  PM2 status and last 50 log lines. Logs may contain personal data.


## Related files
- `.github/workflows/deploy.yml`: deployment pipeline
- `.github/workflows/diagnose.yml`: server status check
- `Dockerfile`: image build
- `.env.example`: bot settings




















