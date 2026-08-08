const axios = require('axios');
const { authenticator } = require('otplib');
require('dotenv').config();

let accessToken = null;
let tokenExpiryTimestamp = 0;

/**
 * Generate Access Token automatically using Dhan TOTP & Credentials from .env
 * Flow:
 * Generate TOTP -> Request Access Token -> Store in memory -> Reuse for every API request
 */
const authenticateDhan = async (forceRefresh = false) => {
  const clientId = process.env.DHAN_CLIENT_ID;
  const pin = process.env.DHAN_PIN;
  const totpSecret = process.env.DHAN_TOTP_SECRET;
  const apiKey = process.env.DHAN_API_KEY;
  const apiSecret = process.env.DHAN_API_SECRET;

  if (!clientId || !totpSecret) {
    throw new Error('Missing DhanHQ credentials (DHAN_CLIENT_ID, DHAN_TOTP_SECRET) in .env file.');
  }

  // Reuse existing valid token unless expired or force refreshed
  const now = Date.now();
  if (!forceRefresh && accessToken && now < tokenExpiryTimestamp) {
    return accessToken;
  }

  console.log('[DhanAuth] Authentication Started');

  try {
    // 1. Generate TOTP using otplib
    const totpToken = authenticator.generate(totpSecret);
    console.log(`[DhanAuth] Generated TOTP code for Client ID: ${clientId}`);

    // 2. Request Access Token from DhanHQ Auth endpoint
    let token = null;

    try {
      const response = await axios.post('https://auth.dhan.co/app/generateAccessToken', null, {
        params: {
          dhanClientId: clientId,
          pin: pin,
          totp: totpToken
        },
        headers: {
          'Content-Type': 'application/json',
          'client-id': clientId,
          'api-key': apiKey
        },
        timeout: 15000
      });

      if (response.data && (response.data.accessToken || response.data.token || response.data.access_token)) {
        token = response.data.accessToken || response.data.token || response.data.access_token;
      }
    } catch (apiErr) {
      console.warn('[DhanAuth] Primary auth endpoint failed, attempting fallback payload structure...', apiErr.message);
      
      // Fallback auth attempt via JSON body payload
      const response = await axios.post('https://auth.dhan.co/app/generateAccessToken', {
        dhanClientId: clientId,
        pin: pin,
        totp: totpToken,
        apiKey: apiKey,
        apiSecret: apiSecret
      }, {
        headers: { 'Content-Type': 'application/json' },
        timeout: 15000
      });

      if (response.data && (response.data.accessToken || response.data.token || response.data.access_token)) {
        token = response.data.accessToken || response.data.token || response.data.access_token;
      }
    }

    if (!token) {
      throw new Error('DhanHQ did not return a valid access token.');
    }

    // 3. Store token in memory (valid for 24 hours = 86400000ms, set expiry buffer to 23h 50m)
    accessToken = token;
    tokenExpiryTimestamp = Date.now() + (23 * 60 * 60 * 1000 + 50 * 60 * 1000);

    console.log('[DhanAuth] Access Token Generated');
    return accessToken;
  } catch (error) {
    const errorMsg = error.response?.data?.errorMessage || error.response?.data?.message || error.message;
    console.error('[DhanAuth] Authentication Error:', errorMsg);
    throw new Error(`DhanHQ Auth failed: ${errorMsg}`);
  }
};

/**
 * Get current stored access token, regenerating if expired
 */
const getDhanAccessToken = async () => {
  if (!accessToken || Date.now() >= tokenExpiryTimestamp) {
    return await authenticateDhan(true);
  }
  return accessToken;
};

/**
 * Create Axios instance pre-configured with Dhan headers & automatic token retry
 */
const getDhanClient = async () => {
  const token = await getDhanAccessToken();
  const clientId = process.env.DHAN_CLIENT_ID;

  const instance = axios.create({
    baseURL: 'https://api.dhan.co/v2',
    headers: {
      'access-token': token,
      'client-id': clientId,
      'Content-Type': 'application/json',
      'Accept': 'application/json'
    },
    timeout: 30000
  });

  // Interceptor to handle automatic 401 token refresh
  instance.interceptors.response.use(
    (response) => response,
    async (error) => {
      if (error.response && error.response.status === 401) {
        console.warn('[DhanAuth] 401 Unauthorized encountered. Regenerating Access Token...');
        try {
          const newToken = await authenticateDhan(true);
          error.config.headers['access-token'] = newToken;
          return await axios.request(error.config);
        } catch (reAuthErr) {
          return Promise.reject(reAuthErr);
        }
      }
      return Promise.reject(error);
    }
  );

  return instance;
};

const getDhanSessionStatus = () => {
  return {
    authenticated: !!accessToken,
    clientId: process.env.DHAN_CLIENT_ID || null,
    expiresAt: tokenExpiryTimestamp ? new Date(tokenExpiryTimestamp).toISOString() : null
  };
};

module.exports = {
  authenticateDhan,
  getDhanAccessToken,
  getDhanClient,
  getDhanSessionStatus
};
