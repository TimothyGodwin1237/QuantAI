# datasetCollectorAPI

Express.js REST API service built with Node.js, Sequelize, PostgreSQL (TimescaleDB), and Angel One SmartAPI JavaScript SDK. It allows fetching 1-minute (and custom interval) market candle datasets and bulk-persisting them into PostgreSQL.

---

## 🛠 Tech Stack

- **Runtime**: Node.js (JavaScript)
- **Framework**: Express.js
- **ORM**: Sequelize
- **Database**: PostgreSQL / TimescaleDB
- **Broker SDK**: SmartAPI JavaScript SDK (`smartapi-javascript`)
- **Authentication**: 2FA TOTP with `otplib`
- **Utilities**: `dotenv`, `axios`, `cors`

---

## 📁 Project Structure

```
datasetCollector
│
├── src
│   ├── config
│   │   ├── database.js               # Sequelize PostgreSQL configuration
│   │   └── smartapi.js               # SmartAPI SDK & TOTP session authentication
│   │
│   ├── models
│   │   └── rawUnderlyingCandles.model.js # Sequelize model for raw_underlying_candles
│   │
│   ├── repositories
│   │   └── rawUnderlyingCandles.repository.js # Bulk database operations & queries
│   │
│   ├── services
│   │   └── historical.service.js      # Business logic & collection workflow
│   │
│   ├── controllers
│   │   └── historical.controller.js   # HTTP Controllers for API endpoints
│   │
│   ├── routes
│   │   └── historical.routes.js       # Express route mappings
│   │
│   ├── collectors
│   │   └── historical.collector.js    # SmartAPI data fetcher & normalizer
│   │
│   ├── app.js                         # Express middleware & app configuration
│   └── server.js                      # DB sync, SmartAPI auth & server startup
│
├── .env                              # Environment variables
├── package.json                      # Project dependencies & scripts
└── README.md                         # Documentation
```

---

## 🗄 Database Schema

### Table: `raw_underlying_candles`

| Column | Type | Constraints / Description |
| :--- | :--- | :--- |
| `id` | `BIGSERIAL` | Primary Key |
| `symbol` | `VARCHAR(30)` | Ticker symbol (e.g. `SBIN`, `NIFTY`) |
| `interval` | `VARCHAR(10)` | Candle timeframe (e.g. `ONE_MINUTE`) |
| `timestamp` | `TIMESTAMP` | Candle open timestamp |
| `open` | `NUMERIC(12,2)` | Open price |
| `high` | `NUMERIC(12,2)` | High price |
| `low` | `NUMERIC(12,2)` | Low price |
| `close` | `NUMERIC(12,2)` | Close price |
| `volume` | `BIGINT` | Traded volume |

*Unique Index*: `idx_raw_candles_symbol_interval_ts` on `(symbol, interval, timestamp)`

---

## ⚙️ Environment Setup (`.env`)

```env
PORT=3000

DB_HOST=localhost
DB_PORT=5432
DB_NAME=trading_market_data
DB_USER=root
DB_PASSWORD=root

SMART_API_KEY=BJI8cQpa
SMART_CLIENT_CODE=T80947
SMART_MPIN=1237
SMART_TOTP_SECRET=I2EDFDJXM7U7EFTDAURV4BKDZQ

NGROK_URL=https://59ef-2401-4900-8902-d17f-f4a1-69bc-b32d-6e80.ngrok-free.app
```

---

## 🚀 Quick Start

### 1. Start TimescaleDB Container
```bash
docker compose up -d
```

### 2. Install Dependencies
```bash
cd datasetCollector
npm install
```

### 3. Run the Application
```bash
npm start
```
*Or in development mode:*
```bash
npm run dev
```

---

## 📡 REST API Documentation

### 1. Health Check
- **Endpoint**: `GET /health`
- **Response**:
```json
{
  "status": true,
  "service": "datasetCollectorAPI",
  "timestamp": "2026-08-04T10:00:00.000Z",
  "uptime": 12.45
}
```

---

### 2. Fetch Historical Candles from SmartAPI (Without Saving)
- **Endpoint**: `GET /api/historical/smartapi` or `POST /api/historical/smartapi`
- **Body / Query Parameters**:
  - `exchange` (optional, default `"NSE"`)
  - `symbol` (optional, e.g. `"SBIN-EQ"`)
  - `symboltoken` (required, e.g. `"3045"`)
  - `interval` (optional, default `"ONE_MINUTE"`)
  - `fromdate` (required, format `"YYYY-MM-DD HH:MM"`)
  - `todate` (required, format `"YYYY-MM-DD HH:MM"`)
- **Example Request**:
```json
POST /api/historical/smartapi
{
  "exchange": "NSE",
  "symbol": "SBIN",
  "symboltoken": "3045",
  "interval": "ONE_MINUTE",
  "fromdate": "2026-08-01 09:15",
  "todate": "2026-08-01 15:30"
}
```

---

### 3. Collect & Bulk Save Candles to Database
- **Endpoint**: `POST /api/historical/collect`
- **Description**: Fetches candles from SmartAPI SDK and bulk inserts them into PostgreSQL database (`raw_underlying_candles`).
- **Example Request**:
```json
POST /api/historical/collect
{
  "exchange": "NSE",
  "symbol": "SBIN",
  "symboltoken": "3045",
  "interval": "ONE_MINUTE",
  "fromdate": "2026-08-01 09:15",
  "todate": "2026-08-01 15:30"
}
```
- **Example Response**:
```json
{
  "status": true,
  "result": {
    "count": 375,
    "inserted": 375,
    "symbol": "SBIN",
    "interval": "ONE_MINUTE",
    "message": "Successfully collected and saved 375 candles."
  }
}
```

---

### 4. Read Stored Candles from Database
- **Endpoint**: `GET /api/historical/stored`
- **Query Parameters**:
  - `symbol` (optional)
  - `interval` (optional)
  - `fromdate` (optional, e.g. `"2026-08-01"`)
  - `todate` (optional, e.g. `"2026-08-02"`)
  - `limit` (optional, default `1000`)
  - `offset` (optional, default `0`)
- **Example Request**:
```
GET /api/historical/stored?symbol=SBIN&interval=ONE_MINUTE&limit=10
```
- **Example Response**:
```json
{
  "status": true,
  "count": 375,
  "returned": 10,
  "data": [
    {
      "id": "1",
      "symbol": "SBIN",
      "interval": "ONE_MINUTE",
      "timestamp": "2026-08-01T03:45:00.000Z",
      "open": 845.5,
      "high": 847.2,
      "low": 844.0,
      "close": 846.8,
      "volume": 24500
    }
  ]
}
```
