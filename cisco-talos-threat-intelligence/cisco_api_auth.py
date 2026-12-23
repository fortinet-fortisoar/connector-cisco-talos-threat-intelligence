"""
Copyright start
MIT License
Copyright (c) 2026 Fortinet Inc
Copyright end
"""

import base64
from time import time

import requests
from connectors.core.connector import get_logger, ConnectorError
from connectors.core.utils import update_connnector_config

logger = get_logger('cisco-talos-threat-intelligence')


def normalize_server_url(server_url):
    """Normalize the configured server URL to an https:// URL without a
    trailing slash. A bare host is prefixed with https:// and an explicit
    http:// URL is upgraded to https://, since the Cisco APIs are only
    served over TLS."""
    server_url = (server_url or '').strip().rstrip('/')
    if not server_url:
        raise ConnectorError('The Server URL is not configured. Please provide the Cisco server URL, '
                             'for example https://visibility.amp.cisco.com')
    if server_url[:7].lower() == 'http://':
        server_url = server_url.replace('http://', 'https://', 1)
    elif server_url[:8].lower() != 'https://':
        server_url = 'https://{0}'.format(server_url)
    return server_url


class CiscoAuth:
    def __init__(self, config):
        self.config = config
        self.server_url = normalize_server_url(config.get('server_url'))
        self.client_id = config.get('client_id')
        self.client_secret = config.get('client_secret')
        self.verify_ssl = config.get('verify_ssl', True)
        self.token_url = '{0}/iroh/oauth2/token'.format(self.server_url)

    def _basic_auth_header(self):
        credentials = '{0}:{1}'.format(self.client_id, self.client_secret)
        return 'Basic {0}'.format(base64.b64encode(credentials.encode('utf-8')).decode('utf-8'))

    def _token_request(self, data):
        """POST the OAuth grant as an 'application/x-www-form-urlencoded' form
        with HTTP Basic authentication (client_id:client_secret)."""
        try:
            headers = {
                'Content-Type': 'application/x-www-form-urlencoded',
                'Accept': 'application/json',
                'Authorization': self._basic_auth_header()
            }
            response = requests.post(self.token_url, data=data, headers=headers, verify=self.verify_ssl)
            if response.status_code in [200, 201, 204]:
                token_resp = response.json()
                if not token_resp.get('access_token'):
                    raise ConnectorError('Authentication failed: the token response did not contain an access token')
                return token_resp
            error_msg = 'Token request failed: {0} - {1}'.format(response.status_code, response.text)
            logger.error(error_msg)
            raise ConnectorError(error_msg)
        except ConnectorError:
            raise
        except Exception as err:
            logger.error('{0}'.format(err))
            raise ConnectorError('{0}'.format(err))

    def acquire_token_with_client_credentials(self):
        logger.info('Requesting a new access token from Cisco Talos using client credentials')
        data = {
            'grant_type': 'client_credentials'
        }
        return self._token_request(data)

    def acquire_token_with_refresh_token(self, refresh_token):
        logger.info('Refreshing the access token using the refresh token')
        data = {
            'grant_type': 'refresh_token',
            'refresh_token': refresh_token
        }
        return self._token_request(data)

    def generate_token(self, refresh_token=None):
        """Return a normalized token dict: accessToken / expiresOn / refresh_token.

        Uses the refresh-token grant when a refresh token is supplied and still
        valid; the Cisco token service rotates the refresh token on every use
        (the previous one is invalidated), so the returned refresh token must
        always replace the stored one. Falls back to client credentials when
        the refresh token is expired or rejected.
        """
        try:
            if refresh_token:
                try:
                    token_resp = self.acquire_token_with_refresh_token(refresh_token)
                except Exception as err:
                    logger.warning('Token refresh failed, falling back to client credentials: {0}'.format(err))
                    token_resp = self.acquire_token_with_client_credentials()
            else:
                token_resp = self.acquire_token_with_client_credentials()
            return {
                'accessToken': token_resp.get('access_token'),
                'expiresOn': (time() + token_resp['expires_in']) if token_resp.get('expires_in') else None,
                'refresh_token': token_resp.get('refresh_token')
            }
        except Exception as err:
            logger.error('{0}'.format(err))
            raise ConnectorError('{0}'.format(err))

    def _update_config(self, token_resp, connector_info):
        self.config['accessToken'] = token_resp.get('accessToken')
        self.config['expiresOn'] = token_resp.get('expiresOn')
        self.config['refresh_token'] = token_resp.get('refresh_token')
        if connector_info and connector_info.get('config_id'):
            try:
                update_connnector_config(connector_info.get('connector_name'),
                                         connector_info.get('connector_version'),
                                         self.config,
                                         self.config['config_id'])
            except Exception as err:
                logger.warning('Could not persist the token to the connector configuration: {0}'.format(err))

    def validate_token(self, config, connector_info):
        """Return a valid 'Bearer <token>' authorization header value,
        generating or refreshing (and persisting) the token as needed."""
        ts_now = time()
        if not config.get('accessToken'):
            logger.info('No cached access token found, generating a new token')
            token_resp = self.generate_token()
            self._update_config(token_resp, connector_info)
        elif config.get('expiresOn') and ts_now > float(config.get('expiresOn')):
            logger.info('Access token expired, refreshing using the refresh token')
            token_resp = self.generate_token(refresh_token=config.get('refresh_token'))
            self._update_config(token_resp, connector_info)
        else:
            logger.debug('Cached access token is valid till {0}'.format(config.get('expiresOn')))
        return 'Bearer {0}'.format(config.get('accessToken'))


def check(config, connector_info):
    """Health-check helper: ensures a valid token can be obtained."""
    try:
        cisco_auth = CiscoAuth(config)
        cisco_auth.validate_token(config, connector_info)
        return True
    except Exception as err:
        raise ConnectorError(str(err))
