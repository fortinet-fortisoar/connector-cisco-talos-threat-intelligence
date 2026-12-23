#### The following enhancements have been made in version 1.0.1 of the Cisco Talos Threat Intelligence Connector:

- This release reworks the connector's authentication to use the documented Cisco XDR OAuth2 token flow (
  `/iroh/oauth2/token`) with automatic access-token reuse and refresh-token-based renewal, instead of requesting a fresh
  token with client credentials on every action call. It also hardens URL handling and error handling for API requests.