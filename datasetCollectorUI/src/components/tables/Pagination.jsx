import React from 'react';
import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight } from 'lucide-react';

export const Pagination = ({
  currentPage = 1,
  totalPages = 1,
  pageSize = 10,
  totalItems = 0,
  onPageChange,
  onPageSizeChange,
}) => {
  const maxPages = Math.max(1, totalPages || Math.ceil(totalItems / pageSize));
  const startItem = totalItems > 0 ? (currentPage - 1) * pageSize + 1 : 0;
  const endItem = Math.min(currentPage * pageSize, totalItems);

  // Generate Shadcn-style pagination page numbers list (e.g., 1, 2, 3, '...', 10)
  const getPageNumbers = () => {
    const pages = [];
    const delta = 1;

    for (let i = 1; i <= maxPages; i++) {
      if (
        i === 1 ||
        i === maxPages ||
        (i >= currentPage - delta && i <= currentPage + delta)
      ) {
        pages.push(i);
      } else if (
        (i === currentPage - delta - 1 && i > 1) ||
        (i === currentPage + delta + 1 && i < maxPages)
      ) {
        pages.push('...');
      }
    }

    // Deduplicate '...'
    return pages.filter((page, index, array) => page !== '...' || array[index - 1] !== '...');
  };

  const pageNumbers = getPageNumbers();

  return (
    <div className="flex flex-col sm:flex-row items-center justify-between gap-4 px-5 py-3.5 bg-[#131722] border-t border-[#2a2e39] rounded-b-xl text-xs font-medium text-slate-400 select-none">
      {/* Items Summary & Page Size Dropdown */}
      <div className="flex flex-wrap items-center gap-4">
        <span className="font-mono-num">
          Showing <strong className="text-slate-200">{startItem}</strong> to{' '}
          <strong className="text-slate-200">{endItem}</strong> of{' '}
          <strong className="text-slate-200">{totalItems.toLocaleString()}</strong> rows
        </span>

        {onPageSizeChange && (
          <div className="flex items-center gap-2 border-l border-[#2a2e39] pl-4">
            <span>Rows per page:</span>
            <select
              value={pageSize}
              onChange={(e) => onPageSizeChange(Number(e.target.value))}
              className="bg-[#181c27] text-slate-200 border border-[#2a2e39] rounded px-2.5 py-1 focus:outline-none focus:border-[#2962ff] font-mono-num text-xs cursor-pointer"
            >
              <option value={10}>10</option>
              <option value={25}>25</option>
              <option value={50}>50</option>
              <option value={100}>100</option>
              <option value={500}>500</option>
            </select>
          </div>
        )}
      </div>

      {/* Shadcn UI Pagination Controls Bar */}
      <div className="flex items-center gap-1 font-mono-num">
        {/* First Page */}
        <button
          type="button"
          onClick={() => onPageChange(1)}
          disabled={currentPage <= 1}
          className="p-1.5 rounded-md hover:bg-[#1f2432] hover:text-slate-100 disabled:opacity-30 disabled:hover:bg-transparent text-slate-400 transition-colors"
          title="First Page"
        >
          <ChevronsLeft className="w-4 h-4" />
        </button>

        {/* Previous Page */}
        <button
          type="button"
          onClick={() => onPageChange(currentPage - 1)}
          disabled={currentPage <= 1}
          className="p-1.5 rounded-md hover:bg-[#1f2432] hover:text-slate-100 disabled:opacity-30 disabled:hover:bg-transparent text-slate-400 transition-colors flex items-center gap-1 mr-1"
          title="Previous Page"
        >
          <ChevronLeft className="w-4 h-4" />
          <span className="hidden md:inline font-sans text-xs">Prev</span>
        </button>

        {/* Numeric Page Buttons */}
        <div className="flex items-center gap-1">
          {pageNumbers.map((p, idx) => {
            if (p === '...') {
              return (
                <span key={`ellipsis-${idx}`} className="px-2 py-1 text-slate-500">
                  ...
                </span>
              );
            }

            const isCurrent = p === currentPage;

            return (
              <button
                key={p}
                type="button"
                onClick={() => onPageChange(p)}
                className={`min-w-[32px] h-8 px-2 rounded-md font-bold text-xs transition-all ${
                  isCurrent
                    ? 'bg-[#2962ff] text-white shadow-md shadow-blue-900/30'
                    : 'bg-[#181c27] text-slate-300 hover:bg-[#202636] hover:text-white border border-[#2a2e39]'
                }`}
              >
                {p}
              </button>
            );
          })}
        </div>

        {/* Next Page */}
        <button
          type="button"
          onClick={() => onPageChange(currentPage + 1)}
          disabled={currentPage >= maxPages || totalItems === 0}
          className="p-1.5 rounded-md hover:bg-[#1f2432] hover:text-slate-100 disabled:opacity-30 disabled:hover:bg-transparent text-slate-400 transition-colors flex items-center gap-1 ml-1"
          title="Next Page"
        >
          <span className="hidden md:inline font-sans text-xs">Next</span>
          <ChevronRight className="w-4 h-4" />
        </button>

        {/* Last Page */}
        <button
          type="button"
          onClick={() => onPageChange(maxPages)}
          disabled={currentPage >= maxPages || totalItems === 0}
          className="p-1.5 rounded-md hover:bg-[#1f2432] hover:text-slate-100 disabled:opacity-30 disabled:hover:bg-transparent text-slate-400 transition-colors"
          title="Last Page"
        >
          <ChevronsRight className="w-4 h-4" />
        </button>
      </div>
    </div>
  );
};
