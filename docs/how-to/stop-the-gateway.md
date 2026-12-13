# Stop the gateway

Choose a maintenance window and wait for active requests to finish. Ctrl-C in the launcher's log view only stops log following. The separate operator console can stay online.

## NVIDIA Docker

Run `docker ps` and identify this checkout's gateway and inference container IDs. Check the project and port if several deployments exist. Set `GATEWAY_ID` and `ENGINE_ID` to the verified IDs before running

```sh
docker stop "${GATEWAY_ID:?Set the gateway container ID first}"
docker stop "${ENGINE_ID:?Set the inference container ID first}"
```

Run `docker ps` again and check that both are absent.

## Apple Silicon

Use `launchctl list | grep 'local.vllm.gateway'` to find the matching pair for this checkout. Set `ENGINE_LABEL` to the engine label without the `.api` suffix. Verify the match before stopping either job.

```sh
launchctl bootout "gui/$(id -u)/${ENGINE_LABEL:?Set the engine label first}.api"
launchctl bootout "gui/$(id -u)/$ENGINE_LABEL"
```

Confirm both labels disappeared from `launchctl list`. Leave the model cache and private state intact. [Restart with the saved profile](start-the-gateway.md) when needed. See [shutdown and recovery](../handbook/operations/startup.md#recover-or-stop).
