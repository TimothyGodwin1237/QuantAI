import apiClient from './axios';

export const optionHistoricalService = {
  /**
   * Connect via WebSocket for real-time 30-day chunk option streaming (CALL & PUT sequentially)
   */
  startOptionCollectionWebSocket(payload, onEvent) {
    const wsUrl = 'ws://localhost:3000/ws/historical';
    let socket = null;

    try {
      socket = new WebSocket(wsUrl);

      socket.onopen = () => {
        console.log('[OptionWebSocket] Connection opened. Sending START_OPTION_COLLECTION...');
        socket.send(
          JSON.stringify({
            action: 'START_OPTION_COLLECTION',
            payload,
          })
        );
      };

      socket.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data);
          onEvent(msg);
        } catch (err) {
          console.error('[OptionWebSocket] Message parse error:', err);
        }
      };

      socket.onerror = (error) => {
        console.warn('[OptionWebSocket] Connection error or backend offline:', error);
        onEvent({
          type: 'WS_ERROR',
          message: 'WebSocket connection failed. Falling back to HTTP request...',
        });
      };

      socket.onclose = () => {
        console.log('[OptionWebSocket] Connection closed.');
      };
    } catch (err) {
      console.warn('[OptionWebSocket] Exception during socket creation:', err);
      onEvent({
        type: 'WS_ERROR',
        message: 'Could not establish WebSocket connection.',
      });
    }

    return {
      close: () => {
        if (socket && socket.readyState === WebSocket.OPEN) {
          socket.close();
        }
      },
      stop: () => {
        if (socket && socket.readyState === WebSocket.OPEN) {
          socket.send(JSON.stringify({ action: 'STOP_OPTION_COLLECTION' }));
        }
      }
    };
  },

  /**
   * HTTP collection fallback
   */
  async fetchAndStoreOptionCandles(payload) {
    try {
      return await apiClient.post('/api/option-historical/collect', payload);
    } catch (err) {
      console.error('[optionHistoricalService] fetchAndStoreOptionCandles error:', err);
      throw err;
    }
  },

  /**
   * Read stored option candles
   */
  async getStoredOptionCandles(params) {
    try {
      return await apiClient.get('/api/option-historical/stored', { params });
    } catch (err) {
      console.error('[optionHistoricalService] getStoredOptionCandles error:', err);
      throw err;
    }
  }
};
