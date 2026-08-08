import React, { useState, useRef, useEffect } from 'react';
import { Search, X, Check, Loader2, TrendingUp, Building, Filter } from 'lucide-react';
import { symbolsService } from '../../services/symbols.service';

export const AutocompleteSearch = ({ value, onChange, placeholder = 'Search symbol or Token ID (e.g. NIFTY, BANKNIFTY, FINNIFTY, SBIN, 1333)' }) => {
  const [query, setQuery] = useState(value?.symbol || '');
  const [activeSegment, setActiveSegment] = useState('ALL'); // ALL, INDEX, STOCKS, NSE, BSE
  const [isOpen, setIsOpen] = useState(false);
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [dbSymbols, setDbSymbols] = useState([]);
  const [isLoading, setIsLoading] = useState(false);
  const wrapperRef = useRef(null);

  // Sync internal search query if parent updates value
  useEffect(() => {
    if (value?.symbol) {
      setQuery(value.symbol);
    }
  }, [value]);

  // Fetch dynamic symbols from PostgreSQL table market_symbols with 300ms debounce
  useEffect(() => {
    let isMounted = true;
    const timer = setTimeout(async () => {
      setIsLoading(true);
      try {
        let exchSeg = '';
        let instType = '';

        if (activeSegment === 'INDEX') {
          instType = 'INDEX';
        } else if (activeSegment === 'STOCKS') {
          instType = 'EQUITY';
        } else if (activeSegment === 'NSE') {
          exchSeg = 'NSE_EQ';
        } else if (activeSegment === 'BSE') {
          exchSeg = 'BSE_EQ';
        }

        const results = await symbolsService.getSymbols(query, exchSeg, instType);
        if (isMounted && Array.isArray(results) && results.length > 0) {
          const formatted = results.map((s) => ({
            symbol: s.symbol,
            name: s.name || s.symbol,
            token: s.token,
            exchange: s.exch_seg || 'NSE_EQ',
            category: (s.instrumenttype || 'EQUITY').toUpperCase(),
          }));
          setDbSymbols(formatted);
        } else if (isMounted) {
          setDbSymbols([]);
        }
      } catch (err) {
        if (isMounted) setDbSymbols([]);
      } finally {
        if (isMounted) setIsLoading(false);
      }
    }, 250);

    return () => {
      isMounted = false;
      clearTimeout(timer);
    };
  }, [query, activeSegment]);

  const displayList = dbSymbols;

  useEffect(() => {
    const handleClickOutside = (e) => {
      if (wrapperRef.current && !wrapperRef.current.contains(e.target)) {
        setIsOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const handleSelect = (item) => {
    setQuery(item.symbol);
    onChange(item);
    setIsOpen(false);
  };

  const handleKeyDown = (e) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setSelectedIndex((prev) => (prev < displayList.length - 1 ? prev + 1 : 0));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setSelectedIndex((prev) => (prev > 0 ? prev - 1 : displayList.length - 1));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (displayList[selectedIndex]) {
        handleSelect(displayList[selectedIndex]);
      }
    } else if (e.key === 'Escape') {
      setIsOpen(false);
    }
  };

  const handleClear = () => {
    setQuery('');
    onChange(null);
    setIsOpen(true);
  };

  const segmentFilters = [
    { id: 'ALL', label: 'All', icon: Filter },
    { id: 'INDEX', label: 'Indices (NIFTY/BANKNIFTY)', icon: TrendingUp },
    { id: 'STOCKS', label: 'Stocks', icon: Building },
    { id: 'NSE', label: 'NSE', icon: null },
    { id: 'BSE', label: 'BSE', icon: null },
  ];

  return (
    <div ref={wrapperRef} className="relative w-full">
      <div className="relative flex items-center">
        {isLoading ? (
          <Loader2 className="absolute left-3.5 w-4 h-4 text-[#2962ff] animate-spin pointer-events-none" />
        ) : (
          <Search className="absolute left-3.5 w-4 h-4 text-slate-400 pointer-events-none" />
        )}
        <input
          type="text"
          value={query}
          onFocus={() => setIsOpen(true)}
          onChange={(e) => {
            setQuery(e.target.value);
            setIsOpen(true);
            setSelectedIndex(0);
          }}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          className="w-full pl-10 pr-9 py-2.5 bg-[#181c27] text-slate-100 placeholder-slate-500 rounded-lg border border-[#2a2e39] focus:outline-none focus:border-[#2962ff] focus:ring-1 focus:ring-[#2962ff] text-sm font-medium transition-all"
        />
        {query && (
          <button
            type="button"
            onClick={handleClear}
            className="absolute right-3 text-slate-400 hover:text-slate-200 p-0.5 rounded"
          >
            <X className="w-4 h-4" />
          </button>
        )}
      </div>

      {/* Autocomplete Dropdown List */}
      {isOpen && (
        <div className="absolute left-0 right-0 top-full mt-1.5 z-50 max-h-80 overflow-hidden rounded-xl border border-[#2a2e39] bg-[#131722] shadow-2xl backdrop-blur-lg flex flex-col">
          {/* Filter Bar */}
          <div className="p-2 bg-[#0b0e14] border-b border-[#2a2e39] flex items-center gap-1 overflow-x-auto shrink-0 select-none">
            <span className="text-[10px] font-bold text-slate-500 uppercase px-2">Filter:</span>
            {segmentFilters.map((tab) => {
              const Icon = tab.icon;
              const isActive = activeSegment === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => {
                    setActiveSegment(tab.id);
                    setSelectedIndex(0);
                  }}
                  className={`px-2.5 py-1 rounded-md text-xs font-semibold flex items-center gap-1.5 transition-all whitespace-nowrap ${
                    isActive
                      ? 'bg-[#2962ff] text-white shadow-md shadow-blue-900/30'
                      : 'text-slate-400 hover:text-slate-200 hover:bg-[#181c27]'
                  }`}
                >
                  {Icon && <Icon className="w-3 h-3" />}
                  <span>{tab.label}</span>
                </button>
              );
            })}
          </div>

          {/* Results List */}
          <div className="overflow-y-auto max-h-64">
            {displayList.length > 0 ? (
              <div className="py-1">
                {displayList.map((item, index) => {
                  const isSelected = value?.symbol === item.symbol;
                  const isHighlighted = index === selectedIndex;
                  const isIndexType = item.category === 'INDEX';

                  return (
                    <button
                      key={`${item.symbol}-${item.token || index}`}
                      type="button"
                      onClick={() => handleSelect(item)}
                      onMouseEnter={() => setSelectedIndex(index)}
                      className={`w-full text-left px-4 py-2.5 flex items-center justify-between transition-colors border-b border-[#2a2e39]/40 last:border-0 ${
                        isHighlighted
                          ? 'bg-[#1e222d]'
                          : isSelected
                          ? 'bg-[#2962ff]/10'
                          : 'hover:bg-[#191d29]'
                      }`}
                    >
                      <div className="flex items-center gap-3">
                        <div className={`w-8 h-8 rounded-lg flex items-center justify-center font-bold text-xs font-mono-num shadow-sm ${
                          isIndexType
                            ? 'bg-amber-500/20 text-amber-400 border border-amber-500/30'
                            : 'bg-blue-500/20 text-blue-400 border border-blue-500/30'
                        }`}>
                          {isIndexType ? 'IDX' : item.symbol.substring(0, 2)}
                        </div>
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="font-bold text-slate-100 text-sm font-mono-num">
                              {item.symbol}
                            </span>
                            <span className="text-[10px] font-semibold px-1.5 py-0.2 bg-[#2a2e39] text-slate-300 rounded font-mono-num">
                              {item.exchange}
                            </span>
                          </div>
                          <span className="text-xs text-slate-400 truncate max-w-[240px] block">
                            {item.name} {item.token ? `(Security ID: ${item.token})` : ''}
                          </span>
                        </div>
                      </div>

                      <div className="flex items-center gap-2">
                        <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full uppercase tracking-wider ${
                          isIndexType
                            ? 'bg-amber-500/10 text-amber-400 border border-amber-500/30'
                            : 'bg-blue-500/10 text-blue-400 border border-blue-500/30'
                        }`}>
                          {isIndexType ? '📈 INDEX' : '🏢 STOCK'}
                        </span>
                        {isSelected && <Check className="w-4 h-4 text-emerald-400" />}
                      </div>
                    </button>
                  );
                })}
              </div>
            ) : (
              <div className="p-5 text-center text-xs text-slate-400">
                {isLoading
                  ? 'Searching database table market_symbols...'
                  : activeSegment === 'INDEX'
                  ? 'No Index instruments found. Click "Refetch Market Symbols" on Dashboard to download scrips.'
                  : 'No matching instruments found in table market_symbols.'}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
