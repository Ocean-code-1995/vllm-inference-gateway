# Serving, deployment and recovery

This package coordinates model startup, readiness and verification. Operators can launch a preapproved profile from the console and use the local CLI to back up or restore gateway state offline.

## Responsibilities

Deployment jobs record which approved selection an operator confirmed and track its outcome. Recovery preserves access and usage databases plus available launch history. Model weights and the identity provider configuration are outside this snapshot.

## Architecture

The [management handler](../api/management/routes/deployments.py) checks the operator role. The job runner checks the profile against `GATEWAY_DEPLOY_PROFILES` and delegates startup to the [launcher](startup.py). The [CLI](../cli/README.md) calls recovery directly with services stopped.

## File structure

| Entry point | Responsibility |
| --- | --- |
| [start](startup.py) | Resolve and confirm profiles, verify approvals and prepare weights |
| [deploy](serving.py) | Wait for readiness, manage log following and promote working settings |
| [smoke_stream](smoke.py) | Test discovery and streamed output on the local gateway |
| [approved](deployments.py) | Resolve allowed target/profile pairs and compute profile digests |
| [Deployments](deployments.py) | Check the confirmed selection, start a job and persist its outcome |
| [snapshot_state](recovery.py) | Stage and verify a backup or restore into a fresh directory |

## Example flow

1. During a cold restore, `snapshot_state` rejects an existing destination and verifies the backup file list and checksums.
2. It copies SQLite databases into staging, checks integrity and restores available last-good and previous profiles.
3. It revokes restored credentials, cancels pending invitations and records the recovery event.
4. The staged directory becomes the destination. Applications need freshly issued keys before resuming inference.

## Related documentation

[Package overview](../README.md) · [Customer installation](../../../docs/how-to/customer-installation.md) · [Recovery tests](../../../tests/test_customer.py)
