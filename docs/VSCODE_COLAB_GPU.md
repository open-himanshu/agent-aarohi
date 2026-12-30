# VS Code + Google Colab GPU workflow

## Purpose

Run notebooks from VS Code while using a temporary Google Colab GPU runtime. The bridge uses a Cloudflare Quick Tunnel (temporary HTTPS URL) and a fresh Jupyter authentication token. It is for interactive development only, not a persistent production service.

## One-time local prerequisites

- VS Code with Microsoft Python and Jupyter extensions.
- Open the `Agent Aarohi` project folder.
- The current Windows setup already has these extensions and Python 3.12 installed.

## Each new Colab runtime session

1. Open `notebooks/Colab_VSCode_Bridge.ipynb` in Google Colab (upload it once if it is not already in Drive).
2. In Colab select **Runtime ? Change runtime type ? T4 GPU**.
3. Run the bridge notebook's setup cell. It verifies CUDA, starts a token-protected Jupyter server on loopback, downloads the Cloudflare tunnel binary into the temporary Colab VM, and starts a temporary HTTPS tunnel.
4. Copy the printed **VS CODE JUPYTER SERVER URL** directly into VS Code. Treat it like a password. Never share it, commit it, or paste it into chat.
5. In VS Code press `Ctrl+Shift+P` ? `Jupyter: Specify Jupyter Server for Connections` ? `Existing`, then paste the URL.
6. Open `notebooks/Aarohi_Veena_T4_Benchmark.ipynb`. Use the kernel picker to select the connected remote Jupyter server/kernel.
7. Run a small check first:

   ```python
   import torch
   print(torch.cuda.is_available())
   print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else "No GPU")
   ```

   Continue only if CUDA is `True` and the GPU is the expected Colab device.

## Security and operational limits

- The tunnel endpoint is internet-reachable. Jupyter authentication remains enabled with a newly generated 256-bit-class random token; the token is embedded in the connection URL. Anyone holding that URL can control the notebook kernel. Keep it private.
- The notebook binds Jupyter to `127.0.0.1`; it does not open the Jupyter port directly to the internet. Cloudflare provides the temporary HTTPS tunnel.
- The bridge is temporary. A Colab runtime restart, disconnect, or tunnel termination invalidates the URL. Rerun the bootstrap cell and reconnect.
- Keep the Colab session alive while using the remote kernel. Colab may reclaim idle or resource-limited runtimes; this is not a guaranteed always-on GPU.
- Do not disable authentication to troubleshoot. If connection fails, share only the error text after removing the tunnel URL and token.
- No Aarohi broker, remote job queue, cloud credentials, social accounts, or publishing functionality is connected by this bridge.

## Troubleshooting

- **No CUDA:** select T4 GPU in Colab and rerun the bootstrap.
- **Jupyter server failed:** inspect `/tmp/aarohi-jupyter.log` inside Colab.
- **Tunnel failed / URL missing:** inspect `/tmp/aarohi-cloudflared.log`; rerun after terminating the previous runtime if necessary.
- **VS Code connection rejected:** verify the full URL including `?token=...`, confirm the Colab cell is still running and the runtime is alive. Never remove the token or turn off authentication.
- **Runtime restarted:** generate a new tunnel and token; the previous connection URL is invalid.
