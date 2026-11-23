// Demo environment: rg-packcheck-demo in Australia East.
using 'main.bicep'

param environmentName = 'demo'

// Your Entra object ID (`az ad signed-in-user show --query id -o tsv`),
// so you can use every resource locally after `az login`.
param developerPrincipalId = readEnvironmentVariable('PACKCHECK_DEVELOPER_OBJECT_ID', '')

// Free while prototyping: no semantic ranker. Switch to basic + 'free'
// semantic plan when the evaluation shows the ranker is worth ~USD 75/month.
param searchSku = 'free'
param semanticSearch = 'disabled'

// Azure blocks OpenAI model deployments on this subscription for now (error
// 715-123420), so they can be switched off: PACKCHECK_DEPLOY_MODELS=false.
param deployModels = bool(readEnvironmentVariable('PACKCHECK_DEPLOY_MODELS', 'true'))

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
]
