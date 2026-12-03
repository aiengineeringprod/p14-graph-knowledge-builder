# Azure deployment (skeleton)

`main.bicep` declares the shape of the Azure footprint: a user-assigned managed identity, an Azure OpenAI account
with chat and embedding deployments, and the outputs the API needs (`AZURE_OPENAI_ENDPOINT`, identity client id).

Not included, and therefore not verified:

- Container Apps environment and the API and UI apps. Wire them to the images built from `backend/` and `frontend/`.
- PostgreSQL Flexible Server with the `vector` extension allow-listed. Run `deploy/init.sql` once.
- Role assignments that let the managed identity call Azure OpenAI (`Cognitive Services OpenAI User`).

Before deploying: run `az bicep build --file deploy/azure/main.bicep`, set `MODEL_PROVIDER=azure`, and confirm the
embedding deployment is 384-dimensional (the schema is `vector(384)`).
