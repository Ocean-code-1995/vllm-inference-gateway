# Start the operator console

**To run a model on your Mac**, use [the CLI](use-the-cli.md) with `gateway start --target apple`. That starts inference and serves Chat when the frontend is built. [Start the gateway](start-the-gateway.md) covers saved profiles.

**To manage API keys**, use the separate operator console below. It runs without a model or GPU. Both services can run at the same time.

## Private development machine

Install Make, uv, Node.js 24, npm and OpenSSL. Run these commands from the repository root.

**Once per certificate on a private Mac**, run `make console-trust`. It prepares the certificate and prints its SHA-256 fingerprint. Check the path and fingerprint before typing `y` and approving any macOS prompt. This grants SSL trust for this certificate in your login keychain. If already trusted, the command exits without prompting. Skip this step on Linux.

**Every launch**, run

```sh
make console-local
```

This prepares a self-signed certificate for `127.0.0.1`, builds the React interface if missing or outdated, and starts the HTTPS server in this terminal. No certificate paths or shell variables are needed. To use a different port, run `make console-local CONSOLE_PORT=8444`.

1. Open [the operator console](https://127.0.0.1:8443/console/) on the same machine. Adjust the port if you changed it.
2. The command prints the certificate path and SHA-256 fingerprint. A self-signed certificate is not automatically trusted. Verify the fingerprint before trusting this certificate through your browser's approved local process. `make console-local` never changes Keychain trust. If Chrome still warns after trusting the certificate, quit and reopen Chrome before signing in.
3. Choose **Operator sign-in** and enter the operator credential printed in that private terminal. **API Keys** should appear beside **Chat**. [Create a service account and key](create-an-api-key.md#use-the-console).
4. To test Chat, start the gateway in another terminal. Enter an inference key in Chat. Keep the operator credential private.

Sign out and press Ctrl-C in the console terminal to stop management and invalidate its sessions. The inference service runs independently.

## Port already in use

If `make console-local` reports `Port 8443 is already in use`, the new process stops before printing an operator credential. A credential from an earlier failed launch cannot sign you in to the running console.

If your console is already running, open [port 8443](https://127.0.0.1:8443/console/) and use the credential from its original terminal. To get a new credential, press Ctrl-C in that terminal and run `make console-local` again. The model stays running.

If you cannot access the original terminal, run `make console-local CONSOLE_PORT=8444` and open [port 8444](https://127.0.0.1:8444/console/) in a private browser window. This uses the same gateway data. Use `make verify-apple CONSOLE_PORT=8444` for the optional rehearsal.

## Prepare only the certificate

```sh
make console-cert
```

This creates the 30-day pair in the ignored `.gateway/console-tls/` directory and prints the public certificate fingerprint. Subsequent runs reuse the pair. Never share `console.key`. To renew the pair, stop the console. If you added Mac trust, run `make console-untrust` before moving the directory aside. This removes the user trust settings for that certificate and leaves the files intact. Move the directory aside, then repeat the [startup steps](#private-development-machine) to create and trust the replacement.

## Managed host

Use the site's trusted certificate for the loopback IP and its matching private key. With `CONSOLE_CERT` and `CONSOLE_PRIVATE_KEY` set to the PEM file paths, run `make console`. This target requires both files and never generates a substitute. See the [operator handbook](../handbook/operations/access.md#local-console) for the underlying CLI and session details.

## Which Make command do I need?

| Task | Command |
| --- | --- |
| Start Apple inference and the gateway | `gateway start --target apple` |
| Build Chat assets only, for example before the first Apple launch | `make console-build` |
| Trust the local certificate on macOS | `make console-trust` |
| Remove that certificate’s user trust settings on macOS | `make console-untrust` |
| Start the local HTTPS operator console | `make console-local` |
| Prepare or check the development certificate only | `make console-cert` |
| Start with a site-provided certificate | `make console` |
| Run the Vite frontend development server | `make console-dev` |
