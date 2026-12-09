# infrastructure/

- Local development services are defined in `../docker-compose.yml` (project `ethiclens`;
  containers `ethiclens-postgres`, `ethiclens-mailpit`; network `ethiclens_net`; volume
  `ethiclens_pgdata`; host ports bound to 127.0.0.1).
- Portable backend image: `../backend/Dockerfile` (compose profile `container`, not started by default).
- Cloud (AWS) deployment: **not provisioned**. Any cloud work requires explicit authorisation
  and must use no-cost resources only.
