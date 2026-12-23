"""
Copyright start
MIT License
Copyright (c) 2026 Fortinet Inc
Copyright end
"""

import requests
from connectors.core.connector import ConnectorError, get_logger
from .cisco_api_auth import CiscoAuth, normalize_server_url

logger = get_logger('cisco-talos-threat-intelligence')


class CiscoTalosThreatIntelligence:
    def __init__(self, config, connector_info):
        self.config = config
        self.connector_info = connector_info
        self.server_url = normalize_server_url(config.get('server_url'))
        self.verify_ssl = config.get('verify_ssl', True)
        logger.info("Initialized CiscoTalosThreatIntelligence with provided configuration")

    def api_request(self, method, endpoint, params=None, data=None, retried=False):
        cisco_auth = CiscoAuth(self.config)
        token = cisco_auth.validate_token(self.config, self.connector_info)
        url = '{0}{1}'.format(self.server_url, endpoint)
        headers = {
            'Authorization': token,
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        }
        logger.info('Making API call: {0} {1}'.format(method.upper(), endpoint))
        try:
            response = requests.request(method, url, json=data, params=params, headers=headers,
                                        verify=self.verify_ssl)
        except requests.exceptions.SSLError:
            raise ConnectorError('SSL certificate validation failed')
        except requests.exceptions.ConnectTimeout:
            raise ConnectorError('The request timed out while trying to connect to the server')
        except requests.exceptions.ReadTimeout:
            raise ConnectorError('The server did not send any data in the allotted amount of time')
        except requests.exceptions.ConnectionError:
            raise ConnectorError('Unable to connect to the server. Please check the URL or your network connection.')
        except Exception as err:
            raise ConnectorError('{0}'.format(err))

        if response.status_code in [200, 201, 204]:
            if response.text:
                return response.json()
            return {}
        if response.status_code == 401 and not retried:
            # The access token was rejected (expired or revoked server side);
            # force a token refresh/re-issue and retry the call exactly once.
            logger.warning('Received 401 from the API, refreshing the access token and retrying once')
            token_resp = cisco_auth.generate_token(refresh_token=self.config.get('refresh_token'))
            cisco_auth._update_config(token_resp, self.connector_info)
            return self.api_request(method, endpoint, params=params, data=data, retried=True)
        logger.error('API call failed: {0} - {1}'.format(response.status_code, response.text))
        raise ConnectorError('API call failed: {0} - {1}'.format(response.status_code, response.text))

    def get_ip_reputation(self, params):
        logger.info('Getting IP reputation')
        payload = [{'type': 'ip', 'value': params.get('ip_address')}]
        return self.api_request('POST', '/iroh/iroh-enrich/observe/observables', data=payload)

    def get_domain_reputation(self, params):
        logger.info('Getting domain reputation')
        payload = [{'type': 'domain', 'value': params.get('domain')}]
        return self.api_request('POST', '/iroh/iroh-enrich/observe/observables', data=payload)

    def get_url_reputation(self, params):
        logger.info('Getting URL reputation')
        payload = [{'type': 'url', 'value': params.get('url')}]
        return self.api_request('POST', '/iroh/iroh-enrich/observe/observables', data=payload)

    def get_file_hash_reputation(self, params):
        logger.info('Getting file hash reputation')
        payload = [{'type': 'sha256', 'value': params.get('file_hash')}]
        return self.api_request('POST', '/iroh/iroh-enrich/observe/observables', data=payload)

    def check_health(self):
        try:
            logger.info('Performing health check')
            response = self.api_request('GET', '/iroh/iroh-enrich/health')
            modules = response.get('modules', [])
            for module in modules:
                if module.get('module') == 'SecureX Global Threat Intelligence' and module.get('status') == 'ok':
                    logger.info('SecureX Global Threat Intelligence module is healthy')
                    return True
            logger.error('SecureX Global Threat Intelligence module is not healthy')
            raise ConnectorError('SecureX Global Threat Intelligence module is not healthy')
        except Exception as e:
            logger.error('Health check error: {0}'.format(str(e)))
            raise ConnectorError('Health check error: {0}'.format(str(e)))


def get_ip_reputation(config, params, connector_info):
    return CiscoTalosThreatIntelligence(config, connector_info).get_ip_reputation(params)


def get_domain_reputation(config, params, connector_info):
    return CiscoTalosThreatIntelligence(config, connector_info).get_domain_reputation(params)


def get_url_reputation(config, params, connector_info):
    return CiscoTalosThreatIntelligence(config, connector_info).get_url_reputation(params)


def get_file_hash_reputation(config, params, connector_info):
    return CiscoTalosThreatIntelligence(config, connector_info).get_file_hash_reputation(params)


def _check_health(config, connector_info):
    return CiscoTalosThreatIntelligence(config, connector_info).check_health()


operations = {
    'get_ip_reputation': get_ip_reputation,
    'get_domain_reputation': get_domain_reputation,
    'get_url_reputation': get_url_reputation,
    'get_file_hash_reputation': get_file_hash_reputation
}
