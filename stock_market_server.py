import sys
import os
import json
from mcp.server.fastmcp import FastMCP
from pathlib import Path
import logging
import signal
import atexit
from contextlib import contextmanager
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import socket
import yfinance as yf
from datetime import datetime
import time
import pandas as pd
from bs4 import BeautifulSoup

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    stream=sys.stderr
)

# Initialize MCP server
mcp = FastMCP("Stock Market Server")
logger = logging.getLogger("StockMarketServer")

# Cache settings
CACHE_DIR = Path("stock_cache")
CACHE_DURATION = 3600  # 1 hour in seconds

# Ensure cache directory exists
CACHE_DIR.mkdir(exist_ok=True)

# Backup stock data for major stocks
BACKUP_STOCK_DATA = {
    # Information Technology
    "TCS.NS": {"name": "Tata Consultancy Services", "sector": "Information Technology"},
    "INFY.NS": {"name": "Infosys Limited", "sector": "Information Technology"},
    "WIPRO.NS": {"name": "Wipro Limited", "sector": "Information Technology"},
    "HCLTECH.NS": {"name": "HCL Technologies", "sector": "Information Technology"},
    "TECHM.NS": {"name": "Tech Mahindra", "sector": "Information Technology"},
    
    # Banking & Financial Services
    "HDFCBANK.NS": {"name": "HDFC Bank", "sector": "Financial Services"},
    "ICICIBANK.NS": {"name": "ICICI Bank", "sector": "Financial Services"},
    "SBIN.NS": {"name": "State Bank of India", "sector": "Financial Services"},
    "AXISBANK.NS": {"name": "Axis Bank", "sector": "Financial Services"},
    "KOTAKBANK.NS": {"name": "Kotak Mahindra Bank", "sector": "Financial Services"},
    
    # Energy & Oil
    "RELIANCE.NS": {"name": "Reliance Industries", "sector": "Energy"},
    "ONGC.NS": {"name": "Oil & Natural Gas Corporation", "sector": "Energy"},
    "BPCL.NS": {"name": "Bharat Petroleum", "sector": "Energy"},
    "IOC.NS": {"name": "Indian Oil Corporation", "sector": "Energy"},
    
    # Consumer Goods & FMCG
    "HINDUNILVR.NS": {"name": "Hindustan Unilever", "sector": "Consumer Goods"},
    "ITC.NS": {"name": "ITC Limited", "sector": "Consumer Goods"},
    "NESTLEIND.NS": {"name": "Nestle India", "sector": "Consumer Goods"},
    "BRITANNIA.NS": {"name": "Britannia Industries", "sector": "Consumer Goods"},
    
    # Healthcare & Pharma
    "SUNPHARMA.NS": {"name": "Sun Pharmaceutical", "sector": "Healthcare"},
    "DRREDDY.NS": {"name": "Dr. Reddy's Laboratories", "sector": "Healthcare"},
    "CIPLA.NS": {"name": "Cipla Limited", "sector": "Healthcare"},
    "DIVISLAB.NS": {"name": "Divi's Laboratories", "sector": "Healthcare"}
}

# Add to existing constants
TOP_STOCKS_CACHE_FILE = CACHE_DIR / "top_stocks.json"
TOP_STOCKS_CACHE_DURATION = 86400  # 24 hours in seconds

# Add NIFTY 50 components list
NIFTY50_COMPONENTS = [
    "RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "HINDUNILVR", "ITC", "SBIN", 
    "BHARTIARTL", "KOTAKBANK", "LT", "AXISBANK", "ASIANPAINT", "MARUTI", "ULTRACEMCO", 
    "TITAN", "BAJFINANCE", "NESTLEIND", "ONGC", "SUNPHARMA", "TECHM", "POWERGRID", 
    "NTPC", "BRITANNIA", "HCLTECH", "HDFC", "ADANIPORTS", "TATAMOTORS", "SHREECEM", 
    "JSWSTEEL", "INDUSINDBK", "IOC", "TATACONSUM", "BPCL", "COALINDIA", "DRREDDY", 
    "EICHERMOT", "GRASIM", "HEROMOTOCO", "HINDALCO", "MM", "M&M", "NTPC", "ONGC", 
    "POWERGRID", "SBIN", "SUNPHARMA", "TATAMOTORS", "TITAN", "ULTRACEMCO", "WIPRO"
]

def get_cached_data(ticker: str) -> dict:
    """
    Retrieve cached stock data if available and not expired.
    
    Args:
        ticker (str): The stock ticker symbol (e.g., 'RELIANCE.NS')
        
    Returns:
        dict: Cached stock data if available and not expired, None otherwise
        Example:
        {
            'ticker': 'RELIANCE.NS',
            'price': 2500.00,
            'name': 'Reliance Industries',
            'sector': 'Energy',
            'timestamp': 1234567890
        }
    """
    cache_file = CACHE_DIR / f"{ticker}.json"
    if cache_file.exists():
        try:
            with open(cache_file, 'r') as f:
                data = json.load(f)
            if time.time() - data['timestamp'] < CACHE_DURATION:
                logger.info(f"Using cached data for {ticker}")
                return data
        except Exception as e:
            logger.error(f"Error reading cache: {e}")
    return None

def save_to_cache(ticker: str, data: dict) -> None:
    """
    Save stock data to cache with timestamp.
    
    Args:
        ticker (str): The stock ticker symbol (e.g., 'RELIANCE.NS')
        data (dict): Stock data to cache
            Example:
            {
                'ticker': 'RELIANCE.NS',
                'price': 2500.00,
                'name': 'Reliance Industries',
                'sector': 'Energy'
            }
    """
    try:
        cache_file = CACHE_DIR / f"{ticker}.json"
        data['timestamp'] = time.time()
        with open(cache_file, 'w') as f:
            json.dump(data, f)
    except Exception as e:
        logger.error(f"Error saving to cache: {e}")

def get_stock_info(ticker: str) -> dict:
    """
    Get stock information with caching and fallback to backup data.
    
    Args:
        ticker (str): The stock ticker symbol (e.g., 'RELIANCE.NS')
        
    Returns:
        dict: Stock information including price, name, and sector
            Example:
            {
                'ticker': 'RELIANCE.NS',
                'price': 2500.00,
                'name': 'Reliance Industries',
                'sector': 'Energy',
                'source': 'yahoo'  # or 'cache' or 'backup'
            }
    """
    try:
        # First try cache
        cached_data = get_cached_data(ticker)
        if cached_data:
            return cached_data
        
        # Make API call
        stock = yf.Ticker(ticker)
        info = stock.info
        
        if not info:
            return None
            
        data = {
            'ticker': ticker,
            'price': info.get('currentPrice', info.get('regularMarketPrice')),
            'name': info.get('longName', info.get('shortName', ticker)),
            'sector': info.get('sector', 'Unknown'),
            'source': 'yahoo'
        }
        
        # Save to cache
        save_to_cache(ticker, data)
        return data
        
    except Exception as e:
        logger.error(f"Error fetching stock info: {e}")
        # Try backup data on error
        if ticker in BACKUP_STOCK_DATA:
            return {
                'ticker': ticker,
                'price': None,
                'name': BACKUP_STOCK_DATA[ticker]['name'],
                'sector': BACKUP_STOCK_DATA[ticker]['sector'],
                'source': 'backup'
            }
        return None

@mcp.tool()
def get_stock_price(ticker: str) -> str:
    """
    Get current stock price with formatted output.
    
    Args:
        ticker (str): The stock ticker symbol (e.g., 'RELIANCE.NS')
        
    Returns:
        str: Formatted string with stock price information
            Example: "💰 Reliance Industries (RELIANCE.NS): ₹2,500.00"
    """
    try:
        info = get_stock_info(ticker)
        if info:
            price_str = f"₹{info['price']:,.2f}" if info.get('price') else "Price unavailable"
            source = "(Cached)" if info.get('source') == 'cache' else "(Backup)" if info.get('source') == 'backup' else ""
            return f"💰 {info['name']} ({ticker}): {price_str} {source}"
        return f"Unable to fetch price for {ticker}"
    except Exception as e:
        logger.error(f"Error: {e}")
        return f"Error fetching price for {ticker}"

@mcp.tool()
def get_sector_stocks(sector: str) -> str:
    """
    Get list of stocks in a specific sector.
    
    Args:
        sector (str): The sector name (e.g., 'Information Technology', 'Financial Services')
            Available sectors:
            - Information Technology
            - Financial Services
            - Energy
            - Consumer Goods
            - Healthcare
            
    Returns:
        str: Formatted string with list of stocks in the sector
            Example:
            "📊 Stocks in Information Technology sector:
            • Tata Consultancy Services (TCS)
            • Infosys Limited (INFY)
            • Wipro Limited (WIPRO)"
    """
    try:
        sector = sector.strip()
        stocks = [(data['name'], ticker.replace('.NS', '')) 
                 for ticker, data in BACKUP_STOCK_DATA.items() 
                 if data['sector'].lower() == sector.lower()]
        
        if not stocks:
            sectors = set(data['sector'] for data in BACKUP_STOCK_DATA.values())
            return (f"No stocks found in {sector} sector.\n"
                   f"Available sectors: {', '.join(sorted(sectors))}")
            
        results = [f"📊 Stocks in {sector} sector:"]
        for name, ticker in sorted(stocks):
            results.append(f"• {name} ({ticker})")
        
        return "\n".join(results)
        
    except Exception as e:
        logger.error(f"Error in get_sector_stocks: {e}")
        return f"Error fetching {sector} sector stocks: {str(e)}"

@mcp.tool()
def get_stock_history(ticker: str, period: str = "1mo", interval: str = "1d") -> str:
    """Get historical stock data for analysis"""
    try:
        # Validate period and interval
        valid_periods = ['1d', '5d', '1mo', '3mo', '6mo', '1y', '2y', '5y', '10y', 'ytd', 'max']
        valid_intervals = ['1m', '2m', '5m', '15m', '30m', '60m', '90m', '1h', '1d', '5d', '1wk', '1mo', '3mo']
        
        if period not in valid_periods:
            return f"Invalid period. Use one of: {', '.join(valid_periods)}"
        if interval not in valid_intervals:
            return f"Invalid interval. Use one of: {', '.join(valid_intervals)}"
        
        # Check cache first
        cache_key = f"{ticker}_{period}_{interval}"
        cached_data = get_cached_data(cache_key)
        if cached_data:
            return json.dumps(cached_data)
        
        # Fetch historical data
        stock = yf.Ticker(ticker)
        hist = stock.history(period=period, interval=interval)
        
        if hist.empty:
            return f"No historical data available for {ticker}"
        
        # Format data
        data = {
            'ticker': ticker,
            'period': period,
            'interval': interval,
            'data': []
        }
        
        for index, row in hist.iterrows():
            data['data'].append({
                'date': index.strftime('%Y-%m-%d %H:%M:%S'),
                'open': float(row['Open']),
                'high': float(row['High']),
                'low': float(row['Low']),
                'close': float(row['Close']),
                'volume': int(row['Volume'])
            })
        
        # Add summary statistics
        data['summary'] = {
            'start_date': data['data'][0]['date'],
            'end_date': data['data'][-1]['date'],
            'price_change': float(hist['Close'][-1] - hist['Close'][0]),
            'price_change_pct': float((hist['Close'][-1] - hist['Close'][0]) / hist['Close'][0] * 100),
            'avg_volume': float(hist['Volume'].mean()),
            'highest_price': float(hist['High'].max()),
            'lowest_price': float(hist['Low'].min())
        }
        
        # Cache the data
        save_to_cache(cache_key, data)
        
        return json.dumps(data)
        
    except Exception as e:
        logger.error(f"Error fetching historical data: {e}")
        return f"Error fetching historical data for {ticker}: {str(e)}"

def test_nse_connection() -> bool:
    """Test NSE API connection and return True if successful"""
    try:
        session = requests.Session()
        base_url = "https://www.nseindia.com"
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
            'Cache-Control': 'max-age=0'
        }
        
        # Get the main page
        response = session.get(base_url, headers=headers, timeout=10)
        response.raise_for_status()
        
        # Get the market data page
        market_url = f"{base_url}/market-data/live-equity-market"
        response = session.get(market_url, headers=headers, timeout=10)
        response.raise_for_status()
        
        # Test API endpoint
        test_url = f"{base_url}/api/equity-stockIndices?index=NIFTY%2050"
        headers.update({
            'X-Requested-With': 'XMLHttpRequest',
            'Referer': f"{base_url}/market-data/live-equity-market"
        })
        
        response = session.get(test_url, headers=headers, timeout=10)
        response.raise_for_status()
        
        # Try to parse response
        data = response.json()
        return True
        
    except Exception as e:
        logger.error(f"NSE connection test failed: {e}")
        return False

@mcp.tool()
def get_top_nse_stocks(category: str = "gainers") -> str:
    """
    Get top performing stocks from NSE NIFTY 50.
    
    Args:
        category (str): The category of stocks to fetch
            Available categories:
            - 'gainers': Top gaining stocks
            - 'losers': Top losing stocks
            - 'most_active': Most actively traded stocks
            
    Returns:
        str: JSON string containing NIFTY 50 index data and top stocks
            Example:
            {
                "nifty50": {
                    "last_price": 22000.00,
                    "change": 150.00,
                    "change_percent": 0.68
                },
                "stocks": [
                    {
                        "symbol": "RELIANCE",
                        "name": "Reliance Industries Ltd",
                        "last_price": 2500.00,
                        "change": 25.50,
                        "change_percent": 1.02,
                        "volume": 1000000
                    }
                ]
            }
    """
    try:
        # Validate category
        valid_categories = ['gainers', 'losers', 'most_active']
        if category not in valid_categories:
            return f"Invalid category. Use one of: {', '.join(valid_categories)}"
        
        # Check cache first
        if TOP_STOCKS_CACHE_FILE.exists():
            try:
                with open(TOP_STOCKS_CACHE_FILE, 'r') as f:
                    cached_data = json.load(f)
                    if time.time() - cached_data['timestamp'] < TOP_STOCKS_CACHE_DURATION:
                        if category in cached_data['data']:
                            return json.dumps(cached_data['data'][category])
            except Exception as e:
                logger.error(f"Error reading top stocks cache: {e}")
        
        # Get data for NIFTY 50 index first
        try:
            nifty50 = yf.Ticker("^NSEI")
            nifty_info = nifty50.info
            
            if not nifty_info:
                return "Unable to fetch NIFTY 50 data"
                
            # Get data for each NIFTY 50 component in smaller batches
            stocks_data = []
            batch_size = 5  # Process 5 stocks at a time
            
            for i in range(0, len(NIFTY50_COMPONENTS), batch_size):
                batch = NIFTY50_COMPONENTS[i:i + batch_size]
                batch_data = []
                
                for symbol in batch:
                    try:
                        stock = yf.Ticker(f"{symbol}.NS")
                        info = stock.info
                        
                        if info and info.get('currentPrice'):
                            stock_data = {
                                'symbol': symbol,
                                'name': info.get('longName', symbol),
                                'last_price': float(info.get('currentPrice', 0)),
                                'change': float(info.get('regularMarketChange', 0)),
                                'change_percent': float(info.get('regularMarketChangePercent', 0)),
                                'volume': int(info.get('regularMarketVolume', 0))
                            }
                            batch_data.append(stock_data)
                    except Exception as e:
                        logger.error(f"Error getting data for {symbol}: {e}")
                        continue
                
                stocks_data.extend(batch_data)
                
                # Add delay between batches
                if i + batch_size < len(NIFTY50_COMPONENTS):
                    time.sleep(1)  # 1 second delay between batches
            
            if not stocks_data:
                return "No stock data available"
            
            # Sort based on category
            if category == 'gainers':
                stocks_data.sort(key=lambda x: x['change_percent'], reverse=True)
            elif category == 'losers':
                stocks_data.sort(key=lambda x: x['change_percent'])
            else:  # most_active
                stocks_data.sort(key=lambda x: x['volume'], reverse=True)
            
            # Take top 10 stocks
            stocks_data = stocks_data[:10]
            
            # Add NIFTY 50 index data
            result = {
                'nifty50': {
                    'last_price': float(nifty_info.get('currentPrice', 0)),
                    'change': float(nifty_info.get('regularMarketChange', 0)),
                    'change_percent': float(nifty_info.get('regularMarketChangePercent', 0))
                },
                'stocks': stocks_data
            }
            
            # Prepare cache data
            cache_data = {
                'timestamp': time.time(),
                'data': {
                    category: result
                }
            }
            
            # Save to cache
            try:
                with open(TOP_STOCKS_CACHE_FILE, 'w') as f:
                    json.dump(cache_data, f)
            except Exception as e:
                logger.error(f"Error saving top stocks cache: {e}")
            
            return json.dumps(result)
            
        except Exception as e:
            logger.error(f"Error fetching stock data: {e}")
            return "Error fetching stock data. Please try again later."
        
    except Exception as e:
        logger.error(f"Error in get_top_nse_stocks: {e}")
        return f"Error fetching top {category} stocks: {str(e)}"

if __name__ == "__main__":
    logger.info("Starting Stock Market Server...")
    
    try:
        # Set default socket timeout
        socket.setdefaulttimeout(30)
        
        # Configure server settings
        server_config = {
            "host": "localhost",
            "port": 3000,
            "debug": True
        }
        
        # Initialize server with proper error handling
        try:
            # Start the server with stdio transport
            mcp.run(transport="stdio", **server_config)
        except Exception as e:
            logger.error(f"Server connection error: {e}")
            # Try alternative transport if stdio fails
            try:
                logger.info("Attempting to start server with alternative transport...")
                mcp.run(transport="http", **server_config)
            except Exception as e2:
                logger.error(f"Alternative transport failed: {e2}")
                raise
        
    except Exception as e:
        logger.error(f"Server initialization error: {e}")
        sys.exit(1)
    finally:
        # Cleanup on exit
        logger.info("Shutting down server...")
        try:
            mcp.shutdown()
        except:
            pass 
