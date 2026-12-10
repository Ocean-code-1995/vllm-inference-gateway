# Verify image inference on target hardware

Open for each target advertised for vision. Record the hardware, runtime version, checkpoint, revision, context limit and image limit. Start a text-image profile and confirm the gateway passes its image readiness probe before advertising image input.

Send the same question with two different known images through the public endpoint. Check that the answers reflect the image content and that the console permits attachments for this deployment. Repeat with a text-only profile and confirm the API rejects images and the console hides the attachment control. Record Apple and NVIDIA results separately.
