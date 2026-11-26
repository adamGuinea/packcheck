// Demo environment: rg-packcheck-demo in Australia East.
using 'main.bicep'

param environmentName = 'demo'

// Your Entra object ID (`az ad signed-in-user show --query id -o tsv`),
// so you can use every resource locally after `az login`.
param developerPrincipalId = readEnvironmentVariable('PACKCHECK_DEVELOPER_OBJECT_ID', '')

// Free while prototyping. The semantic ranker stays off until the evaluation
// shows it helps (ingestion/DECISIONS.md, ING-14).
param searchSku = 'free'
param semanticSearch = 'disabled'

// Azure blocks OpenAI model deployments on this subscription for now (error
// 715-123420), so they can be skipped: PACKCHECK_DEPLOY_OPENAI_MODELS=false.
// The xAI and Cohere deployments below are not blocked.
param deployOpenAiModels = bool(readEnvironmentVariable('PACKCHECK_DEPLOY_OPENAI_MODELS', 'true'))

param modelDeployments = [
  {
    // Default chat model. Regional: processing stays in Australia East.
    name: 'chat-gpt-41-mini'
    model: 'gpt-4.1-mini'
    version: '2025-04-14'
    sku: 'Standard'
    capacity: 50
  }
  {
    // Comparison model for #27. Global: newer, processed wherever Azure has capacity.
    name: 'chat-gpt-5-mini'
    model: 'gpt-5-mini'
    version: '2025-08-07'
    sku: 'GlobalStandard'
    capacity: 50
  }
  {
    name: 'embed-3-small'
    model: 'text-embedding-3-small'
    version: '1'
    sku: 'Standard'
    capacity: 100
  }
  {
    // Chat model in use while the OpenAI ones are blocked (#39). Global: processed
    // wherever Azure has capacity. A reasoning model: its thinking is billed as output.
    name: 'grok-4.7'
    model: 'grok-4.7'
    format: 'xAI'
    version: '1'
    sku: 'GlobalStandard'
    capacity: 50
  }
  {
    // Cheaper Grok models tried against grok-4.7 (docs/model-comparison.md). Global,
    // pay per token, so idle costs nothing. 50 is this subscription's quota for each.
    name: 'grok-4-1-fast-reasoning'
    model: 'grok-4-1-fast-reasoning'
    format: 'xAI'
    version: '1'
    sku: 'GlobalStandard'
    capacity: 50
  }
  {
    name: 'grok-4-1-fast-non-reasoning'
    model: 'grok-4-1-fast-non-reasoning'
    format: 'xAI'
    version: '1'
    sku: 'GlobalStandard'
    capacity: 50
  }
  {
    // Preview: retires 2027-04-06.
    name: 'grok-4-20-non-reasoning'
    model: 'grok-4-20-non-reasoning'
    format: 'xAI'
    version: '1'
    sku: 'GlobalStandard'
    capacity: 50
  }
  {
    // Embedding model in use (#12): 1,536 dimensions by default. Global.
    name: 'embed-v-4-0'
    model: 'embed-v-4-0'
    format: 'Cohere'
    version: '1'
    sku: 'GlobalStandard'
    capacity: 100
  }
]
