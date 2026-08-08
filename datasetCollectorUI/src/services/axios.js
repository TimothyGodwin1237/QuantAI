import axios from 'axios';
import { API_BASE_URL, API_TIMEOUT } from '../constants/api.constants';

// Create a centralized Axios instance
const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: API_TIMEOUT,
  headers: {
    'Content-Type': 'application/json',
    'Accept': 'application/json',
  },
});

// Request Interceptor
apiClient.interceptors.request.use(
  (config) => {
    // Add request timestamp or custom header if needed
    config.metadata = { startTime: new Date() };
    return config;
  },
  (error) => {
    return Promise.reject({
      type: 'REQUEST_ERROR',
      message: 'Failed to send request to backend server.',
      originalError: error,
    });
  }
);

// Response Interceptor
apiClient.interceptors.response.use(
  (response) => {
    const duration = new Date() - response.config.metadata.startTime;
    return {
      ...response.data,
      _meta: {
        status: response.status,
        durationMs: duration,
      },
    };
  },
  (error) => {
    let normalizedError = {
      status: false,
      message: 'An unexpected error occurred.',
      code: 'UNKNOWN_ERROR',
    };

    if (error.code === 'ECONNABORTED') {
      normalizedError = {
        status: false,
        message: 'Request timed out after 30 seconds. Please try again.',
        code: 'TIMEOUT_ERROR',
      };
    } else if (error.response) {
      // Server responded with non-2xx status
      normalizedError = {
        status: false,
        message: error.response.data?.message || `Server Error (${error.response.status})`,
        code: `HTTP_${error.response.status}`,
        details: error.response.data,
      };
    } else if (error.request) {
      // Network Error - backend unreachable
      normalizedError = {
        status: false,
        message: 'Backend server is offline or unreachable at ' + API_BASE_URL,
        code: 'NETWORK_ERROR',
        isNetworkError: true,
      };
    }

    return Promise.reject(normalizedError);
  }
);

export default apiClient;
