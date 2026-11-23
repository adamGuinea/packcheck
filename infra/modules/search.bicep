// Azure AI Search: the hybrid (keyword + vector) index of pack chunks.

param name string
param location string
param tags object

@allowed(['free', 'basic'])
param sku string

@allowed(['disabled', 'free', 'standard'])
param semanticSearch string

param developerPrincipalId string
param developerPrincipalType string

var searchIndexDataContributor = '8ebe5a00-799e-43f5-93ac-243d3dce84a7'
var searchServiceContributor = '7ca78c08-252a-4471-8644-bb5ff32d4ba0' // create and update indexes

resource service 'Microsoft.Search/searchServices@2025-05-01' = {
  name: name
  location: location
  tags: tags
  sku: {
    name: sku
  }
  properties: {
    replicaCount: 1
    partitionCount: 1
    hostingMode: 'Default'
    semanticSearch: semanticSearch
    disableLocalAuth: true // Entra ID only, no admin or query keys
    publicNetworkAccess: 'enabled'
  }
}

resource developerRoles 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for role in [searchIndexDataContributor, searchServiceContributor]: if (!empty(developerPrincipalId)) {
    name: guid(service.id, developerPrincipalId, role)
    scope: service
    properties: {
      principalId: developerPrincipalId
      principalType: developerPrincipalType
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role)
    }
  }
]

output endpoint string = 'https://${service.name}.search.windows.net'
