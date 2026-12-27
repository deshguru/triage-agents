# Deployment guide

From a Google Cloud project to a running URL that only you can open, and back to nothing running.

## What you need

- A Google Cloud project with billing turned on. You must be its owner, and be allowed to create
  budgets on its billing account (Billing Account Administrator, or Costs Manager).
- The [gcloud CLI](https://cloud.google.com/sdk/docs/install) and Docker.
- API keys: OpenAI or Anthropic for the agent, and LangSmith for traces.

```bash
gcloud auth login
cp deploy/env.deploy.example deploy/.env.deploy     # git ignores this file; fill it in
```

If your LangSmith workspace is in the EU, set `LANGSMITH_ENDPOINT` in that file too.

## 1. Limit what the LLM can cost

Do this first. In your model provider's console, create a separate project or workspace for this app,
give it a monthly spend limit, and create a key that only this app uses. If anything goes wrong, that
limit is what stops the spending. The app also refuses more than 30 runs per hour, but it keeps that
count in memory, so the count starts again whenever the app restarts.

## 2. Set up the project (once)

```bash
./deploy/setup.sh
```

It's safe to run again, and doing so applies a changed repository, user or budget amount. It creates:

| What | Why |
|---|---|
| APIs turned on | Cloud Run, the image registry, secrets, sign-in, and access for GitHub Actions |
| Artifact Registry repository `triage-agents` | Holds the container images |
| Service account `docs-triage-run` | The app runs as this account. It can read the three secrets and nothing else |
| Service account `triage-deployer` | GitHub Actions deploys as this account |
| Three empty secrets | For the API keys |
| Workload Identity Federation pool and provider | Lets GitHub Actions sign in without a stored key, only from your repository's `main` branch, started by you |
| A budget alert | Emails you at 50%, 90% and 100% of the amount. It doesn't stop spending |

## 3. Add the API keys

`setup.sh` prints a command for each secret. It reads the key without showing it, and stores it without
a trailing line break:

```bash
read -rs KEY && printf %s "$KEY" | gcloud secrets versions add openai-api-key --project <project> --data-file=-
```

All three secrets need a value, because the deployment refers to all three. If you use only one model
provider, store a placeholder such as `unused` for the other.

## 4. Set up the sign-in page (only for a project without an organization)

Identity-Aware Proxy (IAP) stands in front of the app and lets in only the account that you allow. In a
project that belongs to an organization, Google provides the OAuth client that shows the sign-in page.
In a personal project, you have to create it. Until you do, the app's URL returns `502` with "Empty
Google Account OAuth client ID(s)/secret(s)". Nobody can get in, including you.

1. In the console, open **Google Auth Platform** > **Branding** and click **Get started**. Enter an app
   name, and choose **External** as the audience. If there's a **Test users** section under
   **Audience**, add yourself.
2. Open **Clients** and click **Create client**. Choose **Web application**, and create it.
3. Copy the client ID and the secret.
4. Open the client again, and add this **Authorized redirect URI**, with your client ID in it:

   ```
   https://iap.googleapis.com/v1/oauth/clientIds/CLIENT_ID:handleRedirect
   ```

5. Put both values in `deploy/.env.deploy` as `IAP_CLIENT_ID` and `IAP_CLIENT_SECRET`, and run
   `./deploy/setup.sh` again. It applies them to the whole project, so you do this only once.

Google's reference is [IAP for Cloud Run](https://docs.cloud.google.com/run/docs/securing/identity-aware-proxy-cloud-run).

## 5. Deploy

```bash
./deploy/deploy.sh
```

This takes one or two minutes. It builds the image for Cloud Run's processors, pushes it, tagged with
the git commit, and deploys the service with sign-in on. It allows at most one instance, and none when
the app is idle. Then it gives `ALLOWED_MEMBER` access and prints the URL.

Open the URL and sign in. If Google warns that it hasn't verified the app, continue: it's your own app.
The first page takes a few seconds when no instance is running.

To check a run:

- **Trace:** in LangSmith, project `docs-triage`. Production runs have the tag `prod`.
- **Log:** each run writes one JSON line.

  ```bash
  gcloud logging read 'jsonPayload.event="agent_run"' --project <project> --limit 5
  ```

`/healthz` answers inside the container, but Google's front end returns `404` for that path on the
public URL.

### From the command line

The app accepts only signed-in callers, so a script needs a token. Create a service account that may
open the app, and let yourself act as it. Start `bash` first, because the settings script needs it:

```bash
bash
source deploy/common.sh
CALLER=triage-caller@$PROJECT_ID.iam.gserviceaccount.com
gcloud iam service-accounts create triage-caller --project "$PROJECT_ID"
gcloud iam service-accounts add-iam-policy-binding "$CALLER" --project "$PROJECT_ID" \
  --member "$ALLOWED_MEMBER" --role roles/iam.serviceAccountTokenCreator
gcloud iap web add-iam-policy-binding --project "$PROJECT_ID" --region "$REGION" \
  --resource-type cloud-run --service docs-triage \
  --member "serviceAccount:$CALLER" --role roles/iap.httpsResourceAccessor --condition None
```

In the same shell, get a token, which is valid for an hour, and pass it to the script:

```bash
export IAP_TOKEN="$(gcloud auth print-identity-token --include-email \
  --impersonate-service-account "$CALLER" --audiences "$IAP_CLIENT_ID")"
uv run python scripts/new_feedback.py 1 --url https://<your app>
```

This gives a second account access to the app. If you don't need it, leave it out.

## 6. Destroy

```bash
./deploy/destroy.sh
```

This deletes the service. The images, secrets, accounts and budget stay, so `deploy.sh` is all you need
to bring it back.

## Deploying from GitHub Actions

The **Deploy** and **Destroy** workflows run the same scripts. You start them by hand from the Actions
tab, on `main`.

1. Add the repository secrets and variables that `setup.sh` prints. If you use it, add the variable
   `LANGSMITH_ENDPOINT` too. The project details aren't passwords, but in a public repository anyone
   can read the workflow logs, and GitHub hides secrets there:

   ```bash
   gh secret set GCP_PROJECT_ID --body <value>
   gh variable set GCP_REGION --body <value>
   ```

2. Add the account that may sign in, also as a secret:

   ```bash
   gh secret set IAP_ALLOWED_MEMBER --body user:you@example.com
   ```

3. Under **Settings** > **Environments**, open or create `production`, and add yourself as a
   **required reviewer**. Both workflows then wait for your approval. On GitHub's free plan, this works
   only in public repositories.

No Google Cloud key is stored in GitHub. For each run, GitHub issues a short-lived token, and Google
accepts it only if the repository, the branch and the person who started the run all match.

## What it costs

- **Idle or destroyed:** cents per month, mostly for stored images (about 130 MB each). Delete old ones
  in Artifact Registry if they add up.
- **Each run:** the LLM call. One measured run of scenario s1 on the default model used about 26,000
  input tokens and cost about US$0.01.
- **LangSmith:** the free Developer plan is enough for a demo.
