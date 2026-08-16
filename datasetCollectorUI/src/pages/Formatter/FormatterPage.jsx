import React, { useState, useEffect, useCallback } from 'react';
import { ConfirmationDialog } from '../../components/common/ConfirmationDialog';
import { Pagination } from '../../components/tables/Pagination';
import { databaseService } from '../../services/database.service';
import { useToast } from '../../hooks/useToast';
import {
  Database,
  Trash2,
  ShieldAlert,
  Table as TableIcon,
  Layers,
  CheckSquare,
  Square,
  RefreshCw,
  Search,
  Sparkles,
  XCircle,
  AlertTriangle,
  Filter
} from 'lucide-react';

const FALLBACK_COLUMNS = {
  raw_underlying_candles: ['id', 'symbol', 'token', 'interval', 'timestamp', 'open', 'high', 'low', 'close', 'volume', 'session_progress_percent', 'is_muhurat'],
  raw_option_candles: ['id', 'symbol', 'underlying', 'instrument_token', 'option_type', 'strike', 'expiry_date', 'timestamp', 'days_to_expiry', 'days_to_expiry_percent', 'expiry_progress_percent', 'underlying_close', 'open', 'high', 'low', 'close', 'volume', 'open_interest', 'change_in_oi', 'implied_volatility', 'atm_distance', 'moneyness', 'candle_range', 'premium_return', 'spot_return', 'oi_change_percent', 'session_progress_percent', 'is_muhurat'],
  market_symbols: ['id', 'token', 'symbol', 'name', 'expiry', 'strike', 'instrumenttype', 'exch_seg', 'lotsize', 'tick_size'],
};

// Format column header titles cleanly
const formatHeaderName = (col) => {
  if (!col) return '';
  const c = col.toLowerCase();
  if (c === 'open_interest') return 'OI';
  if (c === 'change_in_oi') return 'Chg in OI';
  if (c === 'days_to_expiry') return 'DTE';
  if (c === 'days_to_expiry_percent') return 'DTE %';
  if (c === 'expiry_progress_percent') return 'Expiry Progress';
  if (c === 'session_progress_percent') return 'Session %';
  if (c === 'is_muhurat') return 'Muhurat';
  if (c === 'underlying_close') return 'Spot Price';
  if (c === 'implied_volatility') return 'IV';
  if (c === 'instrument_token') return 'Token';
  if (c === 'option_type' || c === 'drvoptiontype') return 'Type';
  if (c === 'atm_distance') return 'ATM Dist';
  if (c === 'moneyness') return 'Moneyness';
  if (c === 'candle_range') return 'Range';
  if (c === 'premium_return') return 'Prem Ret';
  if (c === 'spot_return') return 'Spot Ret';
  if (c === 'oi_change_percent') return 'OI Chg %';

  return col
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (char) => char.toUpperCase());
};

// Determine text alignment for columns
const getColumnAlign = (col) => {
  if (!col) return 'text-left';
  const c = col.toLowerCase();
  const numericFields = [
    'open', 'high', 'low', 'close', 'strike', 'volume', 'open_interest',
    'change_in_oi', 'days_to_expiry', 'days_to_expiry_percent',
    'expiry_progress_percent', 'session_progress_percent', 'underlying_close', 'implied_volatility',
    'tick_size', 'lotsize', 'spot', 'atm_distance', 'moneyness',
    'candle_range', 'premium_return', 'spot_return', 'oi_change_percent'
  ];
  if (numericFields.includes(c)) return 'text-right';
  if (['option_type', 'drvoptiontype', 'expiry_flag', 'interval', 'exchange', 'exch_seg', 'is_muhurat'].includes(c)) return 'text-center';
  return 'text-left';
};

// Format table cell values intelligently
const renderCellContent = (col, val) => {
  if (val === null || val === undefined || val === '') {
    return <span className="text-slate-600 font-sans text-[11px]">N/A</span>;
  }

  const c = col.toLowerCase();

  // Boolean / Muhurat Badges
  if (c === 'is_muhurat' || typeof val === 'boolean') {
    const isTrue = val === true || String(val).toLowerCase() === 'true';
    return (
      <span className={`px-2 py-0.5 rounded text-[10px] font-extrabold tracking-wider ${
        isTrue
          ? 'bg-amber-500/20 text-amber-400 border border-amber-500/30'
          : 'bg-slate-700/40 text-slate-400 border border-slate-600/30'
      }`}>
        {isTrue ? 'YES' : 'NO'}
      </span>
    );
  }

  // Option Type Badges
  if (c === 'option_type' || c === 'drvoptiontype') {
    const isCall = String(val).toUpperCase() === 'CALL' || String(val).toUpperCase() === 'CE';
    return (
      <span className={`px-2 py-0.5 rounded text-[10px] font-extrabold tracking-wider ${
        isCall
          ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'
          : 'bg-rose-500/20 text-rose-400 border border-rose-500/30'
      }`}>
        {String(val).toUpperCase()}
      </span>
    );
  }

  // Date / Timestamp formatting
  if (c === 'timestamp' || c === 'created_at' || c === 'updated_at') {
    const d = new Date(val);
    return isNaN(d.getTime()) ? String(val) : d.toLocaleString();
  }

  // Percentage formatting
  if (c.includes('percent')) {
    const num = Number(val);
    return isNaN(num) ? String(val) : `${num.toFixed(2)}%`;
  }

  // Number formatting
  if (typeof val === 'number') {
    if (['open', 'high', 'low', 'close', 'strike', 'underlying_close', 'implied_volatility', 'spot'].includes(c)) {
      return val.toFixed(2);
    }
    return val.toLocaleString();
  }

  return String(val);
};

export const FormatterPage = () => {
  const { toast } = useToast();

  // Active Tab: FORMAT_TABLE or COMPLETE_DB
  const [activeTab, setActiveTab] = useState('FORMAT_TABLE');

  // Database Tables State
  const [tablesList, setTablesList] = useState([]);
  const [selectedTable, setSelectedTable] = useState('raw_underlying_candles');

  // Dynamic Available Columns for selected table
  const [availableColumns, setAvailableColumns] = useState(FALLBACK_COLUMNS.raw_underlying_candles);

  // Server-Side Search Filter State
  const [searchColumn, setSearchColumn] = useState('symbol');
  const [searchQuery, setSearchQuery] = useState('');
  const [debouncedSearchQuery, setDebouncedSearchQuery] = useState('');
  const [isExactMatch, setIsExactMatch] = useState(false);

  // Table Data & Pagination State
  const [tableRows, setTableRows] = useState([]);
  const [totalRecordsCount, setTotalRecordsCount] = useState(0);
  const [currentPage, setCurrentPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [selectedRowIds, setSelectedRowIds] = useState([]);
  const [isLoadingTable, setIsLoadingTable] = useState(false);

  // Alert Dialog State
  const [isDialogOpen, setIsDialogOpen] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState('SELECTED'); // SELECTED, FILTERED, WHOLE_TABLE, COMPLETE_DB
  const [confirmRecordCount, setConfirmRecordCount] = useState(null);

  // Debounce search query (400ms delay)
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearchQuery(searchQuery);
    }, 400);
    return () => clearTimeout(timer);
  }, [searchQuery]);

  const toastRef = React.useRef(toast);
  useEffect(() => {
    toastRef.current = toast;
  }, [toast]);

  // Load user tables on mount
  useEffect(() => {
    let isMounted = true;
    const loadTables = async () => {
      try {
        const res = await databaseService.getDatabaseTables();
        if (isMounted && res && res.tables) {
          const userTables = res.tables.filter(
            (t) =>
              !t.table_name.startsWith('_timescaledb') &&
              !t.table_name.startsWith('spatial_ref') &&
              !t.table_name.includes('catalog')
          );
          setTablesList(userTables);
        }
      } catch (err) {
        console.warn('Failed to fetch user tables:', err);
      }
    };
    loadTables();
    return () => {
      isMounted = false;
    };
  }, []);

  // Fetch records matching table, pagination, and search filters
  const fetchTableRecords = useCallback(
    async (
      tableName,
      query,
      col,
      exact,
      page,
      size
    ) => {
      setIsLoadingTable(true);
      setSelectedRowIds([]);
      try {
        const res = await databaseService.getStoredCandles({
          table: tableName,
          searchColumn: query ? col : undefined,
          searchQuery: query || undefined,
          exactMatch: exact,
          limit: size,
          offset: (page - 1) * size,
          sort: 'id',
          order: 'DESC',
        });

        if (res && res.status) {
          const rows = res.data || [];
          setTableRows(rows);
          setTotalRecordsCount(res.count !== undefined ? res.count : rows.length);

          // Update available columns dynamically based on returned row schema
          if (rows.length > 0) {
            const cols = Object.keys(rows[0]);
            setAvailableColumns(cols);
          } else if (FALLBACK_COLUMNS[tableName]) {
            setAvailableColumns(FALLBACK_COLUMNS[tableName]);
          }
        } else {
          setTableRows([]);
          setTotalRecordsCount(0);
        }
      } catch (err) {
        toastRef.current.error('Failed to load table records.');
        setTableRows([]);
        setTotalRecordsCount(0);
      } finally {
        setIsLoadingTable(false);
      }
    },
    []
  );

  // Trigger data fetch on filter/table/page change
  useEffect(() => {
    if (activeTab === 'FORMAT_TABLE') {
      fetchTableRecords(selectedTable, debouncedSearchQuery, searchColumn, isExactMatch, currentPage, pageSize);
    }
  }, [activeTab, selectedTable, debouncedSearchQuery, searchColumn, isExactMatch, currentPage, pageSize, fetchTableRecords]);

  // Reset to page 1 when target table or search query changes
  useEffect(() => {
    setCurrentPage(1);
    // Update default search columns on table switch
    const cols = FALLBACK_COLUMNS[selectedTable] || [];
    if (cols.length > 0) {
      setAvailableColumns(cols);
      setSearchColumn((prevCol) => (cols.includes(prevCol) ? prevCol : (cols.includes('symbol') ? 'symbol' : cols[0])));
    }
  }, [selectedTable]);

  // Row selection handlers
  const toggleSelectRow = (id) => {
    setSelectedRowIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const toggleSelectAll = () => {
    if (selectedRowIds.length === tableRows.length) {
      setSelectedRowIds([]);
    } else {
      setSelectedRowIds(tableRows.map((r) => r.id || r.token).filter(Boolean));
    }
  };

  const handleClearSearch = () => {
    setSearchQuery('');
    setDebouncedSearchQuery('');
    setCurrentPage(1);
    toast.info('Search query cleared.');
  };

  // Trigger Confirmation Dialog for various delete targets
  const openDeleteModal = (target) => {
    setDeleteTarget(target);
    if (target === 'SELECTED') {
      if (selectedRowIds.length === 0) {
        toast.error('Please select at least one row checkbox to delete.');
        return;
      }
      setConfirmRecordCount(selectedRowIds.length);
    } else if (target === 'FILTERED') {
      if (!debouncedSearchQuery) {
        toast.error('Please type a search term to apply a search filter.');
        return;
      }
      setConfirmRecordCount(totalRecordsCount);
    } else if (target === 'WHOLE_TABLE') {
      setConfirmRecordCount(totalRecordsCount);
    } else if (target === 'COMPLETE_DB') {
      setConfirmRecordCount(null);
    }
    setIsDialogOpen(true);
  };

  // Perform actual delete operation
  const handleConfirmDelete = async () => {
    setIsDeleting(true);
    try {
      let res;
      if (deleteTarget === 'SELECTED') {
        res = await databaseService.deleteBatchRecords(selectedRowIds, selectedTable);
        toast.success(res?.message || `Successfully deleted ${selectedRowIds.length} selected row(s) from "${selectedTable}".`);
      } else if (deleteTarget === 'FILTERED') {
        res = await databaseService.deleteCandles({
          table: selectedTable,
          searchColumn: searchColumn,
          searchQuery: debouncedSearchQuery,
          exactMatch: isExactMatch,
        });
        toast.success(res?.message || `Successfully deleted all records matching "${debouncedSearchQuery}" from "${selectedTable}".`);
      } else if (deleteTarget === 'WHOLE_TABLE') {
        res = await databaseService.deleteCandles({
          table: selectedTable,
        });
        toast.success(res?.message || `Successfully purged whole table "${selectedTable}".`);
      } else if (deleteTarget === 'COMPLETE_DB') {
        res = await databaseService.deleteAllDatabase();
        toast.success(res?.message || 'Complete database wiped clean across ALL tables!');
      }

      setIsDialogOpen(false);
      setSelectedRowIds([]);
      setCurrentPage(1);
      await fetchTableRecords(selectedTable, debouncedSearchQuery, searchColumn, isExactMatch, 1, pageSize);
    } catch (err) {
      toast.error(err?.message || 'Failed to delete records.');
    } finally {
      setIsDeleting(false);
    }
  };

  const getDeleteTitle = () => {
    switch (deleteTarget) {
      case 'SELECTED':
        return `Delete ${selectedRowIds.length} Selected Row(s)?`;
      case 'FILTERED':
        return `Purge All ${totalRecordsCount.toLocaleString()} Records Matching Search Filter?`;
      case 'WHOLE_TABLE':
        return `Purge Whole Table "${selectedTable}"?`;
      case 'COMPLETE_DB':
        return `Format & Truncate ALL Database Tables?`;
      default:
        return 'Confirm Record Deletion';
    }
  };

  const getDeleteDescription = () => {
    switch (deleteTarget) {
      case 'SELECTED':
        return `Are you sure you want to permanently delete the ${selectedRowIds.length} checked row(s) from table "${selectedTable}"?`;
      case 'FILTERED':
        return `Are you sure you want to delete ALL ${totalRecordsCount.toLocaleString()} record(s) matching search term "${debouncedSearchQuery}" in column "${searchColumn}" (${isExactMatch ? 'Exact Match' : 'Partial Match'}) from table "${selectedTable}"?`;
      case 'WHOLE_TABLE':
        return `WARNING! This action will truncate and purge ALL rows in table "${selectedTable}". This action cannot be undone!`;
      case 'COMPLETE_DB':
        return `DANGER ZONE! This action will format, truncate, and drop ALL records across ALL tables in the entire PostgreSQL database (including raw_underlying_candles, raw_option_candles, market_symbols, and all user tables). This action is completely IRREVERSIBLE!`;
      default:
        return 'Selected records will be permanently removed.';
    }
  };

  const totalPages = Math.max(1, Math.ceil(totalRecordsCount / pageSize));

  return (
    <div className="space-y-6">
      {/* Title Header */}
      <div>
        <h2 className="text-xl font-extrabold text-slate-100 tracking-tight flex items-center gap-2.5">
          <Database className="w-5 h-5 text-[#2962ff]" />
          Database Explorer & Maintenance
        </h2>
        <p className="text-xs text-slate-400 mt-1">
          Select any database table, execute dynamic column searches, format selected rows, or purge database tables
        </p>
      </div>

      {/* 2-Tab Navigation Bar */}
      <div className="grid grid-cols-2 gap-2 bg-[#131722] p-1.5 rounded-xl border border-[#2a2e39] max-w-xl">
        <button
          type="button"
          onClick={() => setActiveTab('FORMAT_TABLE')}
          className={`py-2.5 px-4 text-xs font-bold rounded-lg transition-all flex items-center justify-center gap-2 ${
            activeTab === 'FORMAT_TABLE'
              ? 'bg-[#2962ff] text-white shadow-md shadow-blue-900/30 font-extrabold'
              : 'text-slate-400 hover:text-slate-200 hover:bg-[#191d28]'
          }`}
        >
          <TableIcon className="w-4 h-4 text-amber-400" />
          <span>Format Table</span>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab('COMPLETE_DB')}
          className={`py-2.5 px-4 text-xs font-bold rounded-lg transition-all flex items-center justify-center gap-2 ${
            activeTab === 'COMPLETE_DB'
              ? 'bg-rose-600 text-white shadow-md shadow-rose-900/30 font-extrabold'
              : 'text-rose-400 hover:text-rose-300 hover:bg-rose-500/10'
          }`}
        >
          <ShieldAlert className="w-4 h-4" />
          <span>Complete Database</span>
        </button>
      </div>

      {/* TAB 1: FORMAT TABLE */}
      {activeTab === 'FORMAT_TABLE' && (
        <div className="space-y-6">
          {/* Target Table Selector Header */}
          <div className="p-5 rounded-xl border border-[#2a2e39] bg-[#131722] shadow-xl flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <Layers className="w-5 h-5 text-[#2962ff]" />
              <div>
                <span className="text-xs font-semibold text-slate-400 block uppercase tracking-wider">Target Table</span>
                <select
                  value={selectedTable}
                  onChange={(e) => setSelectedTable(e.target.value)}
                  className="bg-[#181c27] text-slate-100 font-bold text-xs rounded-lg border border-[#2a2e39] px-3.5 py-2 focus:outline-none focus:border-[#2962ff] cursor-pointer mt-0.5"
                >
                  {tablesList.length > 0 ? (
                    tablesList.map((t) => (
                      <option key={t.table_name} value={t.table_name} className="bg-[#131722]">
                        {t.table_name} ({t.row_estimate.toLocaleString()} rows)
                      </option>
                    ))
                  ) : (
                    <>
                      <option value="raw_underlying_candles" className="bg-[#131722]">
                        raw_underlying_candles
                      </option>
                      <option value="raw_option_candles" className="bg-[#131722]">
                        raw_option_candles
                      </option>
                      <option value="market_symbols" className="bg-[#131722]">
                        market_symbols
                      </option>
                    </>
                  )}
                </select>
              </div>
            </div>

            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => fetchTableRecords(selectedTable)}
                disabled={isLoadingTable}
                className="px-3.5 py-2 text-xs font-semibold text-slate-300 bg-[#181c27] hover:bg-[#222736] rounded-lg border border-[#2a2e39] transition-all flex items-center gap-2"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isLoadingTable ? 'animate-spin' : ''}`} />
                <span>Refresh Records</span>
              </button>

              <button
                type="button"
                onClick={() => openDeleteModal('WHOLE_TABLE')}
                className="px-4 py-2 text-xs font-bold text-white bg-rose-600 hover:bg-rose-500 rounded-lg shadow-lg shadow-rose-900/30 transition-all flex items-center gap-2"
              >
                <Trash2 className="w-4 h-4" />
                <span>Format Whole Table</span>
              </button>
            </div>
          </div>

          {/* DYNAMIC SERVER-SIDE SEARCH & FILTER CONTROLS */}
          <div className="p-5 rounded-xl border border-[#2a2e39] bg-[#131722] shadow-xl space-y-4">
            <div className="flex items-center justify-between pb-2 border-b border-[#2a2e39]">
              <div className="flex items-center gap-2">
                <Filter className="w-4 h-4 text-[#2962ff]" />
                <h3 className="text-sm font-bold text-slate-200">Server-Side Search & Dynamic Column Filter</h3>
              </div>
              {debouncedSearchQuery && (
                <button
                  type="button"
                  onClick={() => openDeleteModal('FILTERED')}
                  className="text-xs text-rose-400 hover:text-rose-300 font-bold flex items-center gap-1.5 px-3 py-1 bg-rose-500/10 border border-rose-500/30 rounded-md"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  <span>Purge All {totalRecordsCount.toLocaleString()} Search Matching Records</span>
                </button>
              )}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-4 gap-4 p-4 rounded-lg bg-[#0b0e14] border border-[#2a2e39]/60">
              <div>
                <label className="text-xs font-semibold text-slate-400 uppercase tracking-wider block mb-1.5 flex items-center gap-1">
                  <Sparkles className="w-3 h-3 text-amber-400" />
                  <span>Search Column</span>
                </label>
                <select
                  value={searchColumn}
                  onChange={(e) => setSearchColumn(e.target.value)}
                  className="w-full px-3 py-2 bg-[#181c27] text-slate-100 rounded-lg border border-[#2a2e39] focus:outline-none focus:border-[#2962ff] text-xs font-medium cursor-pointer"
                >
                  {availableColumns.map((col) => (
                    <option key={col} value={col} className="bg-[#131722]">
                      {col} ({formatHeaderName(col)})
                    </option>
                  ))}
                </select>
              </div>

              <div className="md:col-span-3 space-y-2">
                <div className="flex items-center justify-between">
                  <label className="text-xs font-semibold text-slate-400 uppercase tracking-wider block">
                    Server-Side Search Term / Query
                  </label>
                  {searchQuery && (
                    <button
                      type="button"
                      onClick={handleClearSearch}
                      className="text-rose-400 hover:text-rose-300 text-[11px] font-normal flex items-center gap-1"
                    >
                      <XCircle className="w-3 h-3" />
                      <span>Clear Search</span>
                    </button>
                  )}
                </div>

                <div className="relative flex items-center">
                  <Search className="absolute left-3 w-4 h-4 text-slate-400 pointer-events-none" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder={`Type search query in column "${searchColumn}"...`}
                    className="w-full pl-10 pr-4 py-2 bg-[#181c27] text-slate-100 placeholder-slate-500 rounded-lg border border-[#2a2e39] focus:outline-none focus:border-[#2962ff] text-xs font-mono-num"
                  />
                </div>

                {/* Exact Match Checkbox */}
                <div className="pt-1">
                  <label
                    onClick={() => setIsExactMatch(!isExactMatch)}
                    className="inline-flex items-center gap-2 text-xs font-semibold text-slate-300 hover:text-white cursor-pointer select-none transition-colors"
                  >
                    {isExactMatch ? (
                      <CheckSquare className="w-4 h-4 text-[#2962ff]" />
                    ) : (
                      <Square className="w-4 h-4 text-slate-500" />
                    )}
                    <span>Match Exact Full Word</span>
                  </label>
                </div>
              </div>
            </div>
          </div>

          {/* DYNAMIC MULTI-SELECT CHECKBOX DATA TABLE */}
          <div className="p-5 rounded-xl border border-[#2a2e39] bg-[#131722] shadow-xl space-y-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider">
                Table Records ({totalRecordsCount.toLocaleString()} Total Matches)
              </span>

              {selectedRowIds.length > 0 && (
                <button
                  type="button"
                  onClick={() => openDeleteModal('SELECTED')}
                  className="px-4 py-2 text-xs font-bold text-white bg-rose-600 hover:bg-rose-500 rounded-lg shadow-lg shadow-rose-900/30 transition-all flex items-center gap-2"
                >
                  <Trash2 className="w-4 h-4" />
                  <span>Delete Selected ({selectedRowIds.length})</span>
                </button>
              )}
            </div>

            <div className="w-full overflow-x-auto bg-[#0b0e14] border border-[#2a2e39] rounded-t-xl">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-[#2a2e39] bg-[#181c27] text-[11px] font-bold uppercase tracking-wider text-slate-400 select-none">
                    <th className="py-3.5 px-4 w-10 text-center">
                      <button
                        type="button"
                        onClick={toggleSelectAll}
                        className="text-slate-400 hover:text-slate-200"
                        title="Select / Deselect All Rows"
                      >
                        {selectedRowIds.length > 0 && selectedRowIds.length === tableRows.length ? (
                          <CheckSquare className="w-4 h-4 text-[#2962ff]" />
                        ) : (
                          <Square className="w-4 h-4 text-slate-500" />
                        )}
                      </button>
                    </th>

                    {/* DYNAMIC COLUMN HEADERS */}
                    {availableColumns.map((col) => (
                      <th key={col} className={`py-3.5 px-4 ${getColumnAlign(col)}`}>
                        {formatHeaderName(col)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#2a2e39]/60 text-xs font-mono-num">
                  {tableRows && tableRows.length > 0 ? (
                    tableRows.map((row) => {
                      const rowId = row.id || row.token || row.instrument_token;
                      const isChecked = selectedRowIds.includes(rowId);

                      return (
                        <tr
                          key={rowId || Math.random()}
                          onClick={() => rowId && toggleSelectRow(rowId)}
                          className={`cursor-pointer transition-colors ${
                            isChecked ? 'bg-[#2962ff]/15' : 'hover:bg-[#131722]'
                          }`}
                        >
                          <td className="py-3 px-4 text-center" onClick={(e) => e.stopPropagation()}>
                            <button
                              type="button"
                              onClick={() => rowId && toggleSelectRow(rowId)}
                              className="text-slate-400 hover:text-slate-200"
                            >
                              {isChecked ? (
                                <CheckSquare className="w-4 h-4 text-[#2962ff]" />
                              ) : (
                                <Square className="w-4 h-4 text-slate-600" />
                              )}
                            </button>
                          </td>

                          {/* DYNAMIC ROW CELLS */}
                          {availableColumns.map((col) => (
                            <td key={col} className={`py-3 px-4 ${getColumnAlign(col)} text-slate-300 font-semibold`}>
                              {renderCellContent(col, row[col])}
                            </td>
                          ))}
                        </tr>
                      );
                    })
                  ) : (
                    <tr>
                      <td colSpan={availableColumns.length + 1} className="py-8 text-center text-slate-400 font-sans">
                        No rows found in target table "{selectedTable}".
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            {/* PAGINATION */}
            <Pagination
              currentPage={currentPage}
              totalPages={totalPages}
              pageSize={pageSize}
              totalItems={totalRecordsCount}
              onPageChange={setCurrentPage}
              onPageSizeChange={(newSize) => {
                setPageSize(newSize);
                setCurrentPage(1);
              }}
            />
          </div>
        </div>
      )}

      {/* TAB 2: COMPLETE DATABASE */}
      {activeTab === 'COMPLETE_DB' && (
        <div className="p-8 rounded-xl border border-rose-500/30 bg-[#131722] shadow-2xl space-y-6">
          <div className="p-6 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 space-y-3">
            <div className="flex items-center gap-3 text-base font-extrabold text-rose-400">
              <AlertTriangle className="w-6 h-6 shrink-0" />
              <span>DANGER ZONE: Format & Truncate ALL Database Tables</span>
            </div>
            <p className="text-xs leading-relaxed text-slate-300">
              This action will truncate, format, and drop ALL records across <strong className="text-rose-400">EVERY user table in the entire PostgreSQL database</strong> (including <code className="text-rose-400 font-mono-num font-bold">raw_underlying_candles</code>, <code className="text-rose-400 font-mono-num font-bold">raw_option_candles</code>, <code className="text-rose-400 font-mono-num font-bold">market_symbols</code>, and all user-created tables). All database records will be permanently erased.
            </p>
          </div>

          <div className="flex justify-end">
            <button
              type="button"
              onClick={() => openDeleteModal('COMPLETE_DB')}
              className="px-6 py-3 text-xs font-extrabold text-white bg-rose-600 hover:bg-rose-500 rounded-lg shadow-xl shadow-rose-900/40 transition-all flex items-center gap-2"
            >
              <Trash2 className="w-4 h-4" />
              <span>Format All Database Tables</span>
            </button>
          </div>
        </div>
      )}

      {/* Confirmation Alert Dialog */}
      <ConfirmationDialog
        isOpen={isDialogOpen}
        onClose={() => setIsDialogOpen(false)}
        onConfirm={handleConfirmDelete}
        title={getDeleteTitle()}
        description={getDeleteDescription()}
        recordCount={confirmRecordCount}
        confirmText="Confirm & Delete"
        isDanger={true}
        isLoading={isDeleting}
      />
    </div>
  );
};
