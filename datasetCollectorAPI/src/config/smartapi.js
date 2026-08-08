const { SmartAPI } = require('smartapi-javascript');
const { authenticator } = require('otplib');
require('dotenv').config();

let smartApiInstance = null;
let sessionData = null;

const getSmartApiInstance = () => {
  if (!smartApiInstance) {
    smartApiInstance = new SmartAPI({
      api_key: process.env.SMART_API_KEY
    });
  }
  return smartApiInstance;
};

const authenticateSmartAPI = async () => {
  const smartApi = getSmartApiInstance();

  const apiKey = process.env.SMART_API_KEY;
  const clientCode = process.env.SMART_CLIENT_CODE;
  const mpin = process.env.SMART_MPIN;
  const totpSecret = process.env.SMART_TOTP_SECRET;

  if (!apiKey || !clientCode || !mpin || !totpSecret) {
    throw new Error('Missing SmartAPI credentials in environment variables.');
  }

  const totpToken = authenticator.generate(totpSecret);

  try {
    console.log(`[SmartAPI] Authenticating client ${clientCode}...`);
    const response = await smartApi.generateSession(clientCode, mpin, totpToken);

    if (response && response.status) {
      sessionData = response.data;
      console.log('[SmartAPI] Session authenticated successfully.');
      return response.data;
    } else {
      const errMsg = response ? (response.message || response.errorcode) : 'Unknown response';
      throw new Error(`SmartAPI Auth failed: ${errMsg}`);
    }
  } catch (error) {
    console.error('[SmartAPI] Authentication error:', error.message || error);
    throw error;
  }
};

const getSessionData = () => sessionData;

module.exports = {
  getSmartApiInstance,
  authenticateSmartAPI,
  getSessionData
};
