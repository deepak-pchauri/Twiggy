# AWS deployment runbook

This is a proposed deployment, with no AWS resources provisioned. EC2, ECR, network traffic, public IPs and RDS may incur charges. Set an account budget and pick a region before provisioning.

1. Create a PostgreSQL RDS instance in a private subnet, an EC2 Linux host with Docker Compose and two private ECR repositories. Allow database port 5432 only from the host security group. Give EC2 an instance role for ECR reads and access to only the required secrets. Use Systems Manager for shell access.
2. Build for the same CPU architecture as EC2. From an authenticated release environment use the commands below, with AWS_REGION, REGISTRY (account ECR hostname) and TAG (commit SHA) set. Configure the repositories as twiggy-api and twiggy-web.
3. On EC2 copy docker-compose.yml and deployment/nginx/default.conf preserving their paths. Obtain JWT_SECRET, GEMINI_API_KEY, POSTGRES_PASSWORD and RDS_URL via a secret manager. Use a URL-escaped password and configure certificate verification with the RDS CA for production. Set BACKEND_IMAGE and FRONTEND_IMAGE to the pushed tags. Never put credentials in Git or frontend bundles.
4. Mount the CA in both Python services and migrate. Compose includes a local db dependency for development. For RDS, remove the db service and migrate.depends_on from the deployment copy. Authenticate to ECR, run docker compose pull and docker compose up -d --no-build. Check logs and migration state.
5. Put a TLS reverse proxy on the host with a certificate for your domain. Forward to 127.0.0.1:8080 with buffering disabled for /api/chat, /api/events and /mcp. Allow external HTTPS only, plus HTTP if needed for certificate renewal. Preserve Authorization. Configure FastMCP allowed origins for any browser-based clients. Test the public HTTPS /mcp with Inspector and a fresh test token.
6. Before public traffic add request quotas to signup, login, eval token creation and paid chat. Configure monitoring, log redaction, backups, token revocation, periodic cleanup of eval accounts and rollback to the previous image tag. Keep a single simulator worker or coordinate workers with database locks.

```sh
aws ecr get-login-password --region "$AWS_REGION" | docker login --username AWS --password-stdin "$REGISTRY"
docker build -t "$REGISTRY/twiggy-api:$TAG" .
docker build -t "$REGISTRY/twiggy-web:$TAG" frontend
docker push "$REGISTRY/twiggy-api:$TAG"
docker push "$REGISTRY/twiggy-web:$TAG"
```
