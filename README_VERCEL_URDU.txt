# NEXUS AI Cloud API — Vercel package

## Deploy
1. Upload **the contents of this ZIP** to the top level (root) of the GitHub repository.
   The repository root must contain `main.py`, `requirements.txt`, and the `app/` folder.
2. In Vercel, import that GitHub repository. If Vercel asks for a Root Directory, leave it as `./`.
3. Deploy. No Dockerfile, Render config, custom build command, or `vercel.json` is required for FastAPI auto-detection.
4. In Vercel Project → Settings → Environment Variables, add:
   - `APP_TOKEN` = a long random secret of your own
   - `BINANCE_TESTNET` = `true`
   - `DEFAULT_SYMBOL` = `BTC/USDT`
   - `TIMEFRAME` = `5m`
   - `MAX_TRADE_USDT` = `10`
   - `LEVERAGE` = `1`
   Redeploy after adding/changing environment variables.
5. Test `https://YOUR-PROJECT.vercel.app/` then `/health` then `/docs`.

## Android connection
Use the deployed base URL and the same `APP_TOKEN` in the Android app's Cloud settings.
Do not paste API tokens or Binance keys into chat.

## Important limits / safety
- This is a Testnet-only starter. Keep `BINANCE_TESTNET=true`.
- Never enable real-money trading with this package.
- The signal's stop-loss/take-profit are estimates only. This code does not place protective exit orders.
- `/api/history` uses SQLite at `/tmp` by default. Vercel serverless storage is temporary; history can reset between instances/deployments. This is not durable trade accounting.
- Vercel Functions are request-driven, not a 24/7 trading worker. This package does not run a continuous background trading loop.
