"""Deprecated compatibility shim for the removed Finviz-first patch."""

import logging


logger = logging.getLogger(__name__)


def get_stock_info_with_finviz(self, ticker):
    """Delegate to DataFetcher so current source and freshness rules apply."""
    logger.warning(
        "get_stock_info_with_finviz is deprecated; using DataFetcher.get_stock_info"
    )
    return self.get_stock_info(ticker)
