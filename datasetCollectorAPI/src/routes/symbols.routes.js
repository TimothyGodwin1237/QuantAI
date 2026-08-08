const express = require('express');
const router = express.Router();
const symbolsController = require('../controllers/symbols.controller');

router.get('/', symbolsController.getSymbols);
router.get('/count', symbolsController.getSymbolsCount);
router.post('/refetch', symbolsController.refetchSymbols);
router.post('/login', symbolsController.loginDhan);

module.exports = router;
