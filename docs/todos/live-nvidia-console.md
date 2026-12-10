# Verify the console on a live NVIDIA GPU

**Status:** Open. Apple and fixture results are recorded in the [accepted console review](../review/archive/test-console.md).

On a CUDA host, start the NVIDIA deployment and send a streamed completion from the console. Check that the reply arrives incrementally and that its output-token badge matches the final stream usage. Then send two concurrent chat requests with distinct prompts and verify each stream ends with its own reply and `[DONE]`. Record the GPU, driver, runtime version, model revision and prompts when the test is run.

During the same run, verify the terminal follower shows both inference and gateway logs. Match each completed stream to its final gateway event by request ID.

Start once with an empty disposable cache. Set `public-model-name: chat-model` and confirm discovery, readiness and chat use that name. Change a serving limit and relaunch the same revision to verify the new limit and cached weights. Restart Docker and repeat the authenticated request without interactive setup. Verify the private engine has no public port. Record the image digest, GPU and driver, context and memory settings, and cold and cached startup times before choosing production defaults.
