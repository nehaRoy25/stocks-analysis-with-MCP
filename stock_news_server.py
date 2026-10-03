import sys
import os
import json
from mcp.server.fastmcp import FastMCP
from pathlib import Path
import logging
import requests
import time
from datetime import datetime, timedelta
import yfinance as yf
import socket
import signal
import atexit
import traceback
from typing import List, Dict, Optional

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    stream=sys.stderr
)

logger = logging.getLogger("StockNewsServer")

# Set default socket timeout
socket.setdefaulttimeout(30)

# Initialize MCP server with error handling
try:
    mcp = FastMCP("Stock News Server")
    logger.info("MCP server initialized successfully")
except Exception as e:
    logger.error(f"Failed to initialize MCP server: {e}")
    sys.exit(1)

# Cache settings
CACHE_DIR = Path(__file__).resolve().parent / "news_cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DURATION = 3600  # 1 hour in seconds

# Ensure cache directory exists
CACHE_DIR.mkdir(exist_ok=True)

# News API configuration
NEWS_API_KEY = os.getenv("NEWS_API_KEY")
if not NEWS_API_KEY:
    logger.warning("NEWS_API_KEY not found in environment variables. Please set it using:")
    logger.warning("PowerShell: $env:NEWS_API_KEY = 'your_api_key_here'")
    logger.warning("Or permanently: [System.Environment]::SetEnvironmentVariable('NEWS_API_KEY', 'your_api_key_here', 'User')")
    logger.warning("You can get a free API key from https://newsapi.org/")
    NEWS_API_KEY = "YOUR_API_KEY_HERE"  # Replace this with your actual API key if not using environment variable

# Alpha Vantage API configuration
ALPHA_VANTAGE_API_KEY = os.getenv("ALPHA_VANTAGE_API_KEY")
if not ALPHA_VANTAGE_API_KEY:
    logger.warning("ALPHA_VANTAGE_API_KEY not found in environment variables. Please set it using:")
    logger.warning("PowerShell: $env:ALPHA_VANTAGE_API_KEY = 'your_api_key_here'")
    logger.warning("Or permanently: [System.Environment]::SetEnvironmentVariable('ALPHA_VANTAGE_API_KEY', 'your_api_key_here', 'User')")
    logger.warning("You can get a free API key from https://www.alphavantage.co/")
    ALPHA_VANTAGE_API_KEY = "YOUR_API_KEY_HERE"  # Replace this with your actual API key if not using environment variable

NEWS_API_URL = "https://newsapi.org/v2/everything"

# Backup stock data for major stocks
BACKUP_STOCK_DATA = {
    "RELIANCE.NS": {"name": "Reliance Industries Limited", "sector": "Energy"},
    "INFY.NS": {"name": "Infosys Limited", "sector": "Information Technology"},
    "TCS.NS": {"name": "Tata Consultancy Services", "sector": "Information Technology"},
    "HDFCBANK.NS": {"name": "HDFC Bank", "sector": "Financial Services"},
    "ICICIBANK.NS": {"name": "ICICI Bank", "sector": "Financial Services"}
}

def cleanup():
    """Cleanup function to be called on exit"""
    logger.info("Cleaning up resources...")
    try:
        # Close any open connections
        requests.Session().close()
    except Exception as e:
        logger.error(f"Error during cleanup: {e}")

def signal_handler(signum, frame):
    """Handle termination signals"""
    logger.info(f"Received signal {signum}")
    cleanup()
    sys.exit(0)

# Register cleanup handlers
atexit.register(cleanup)
signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)

def get_cached_news(ticker: str) -> dict:
    """
    Retrieve cached news data if available and not expired.
    
    Args:
        ticker (str): The stock ticker symbol (e.g., 'RELIANCE.NS')
        
    Returns:
        dict: Cached news data if available and not expired, None otherwise
            Example:
            {
                'ticker': 'RELIANCE.NS',
                'news': [
                    {
                        'title': 'Reliance announces new investment',
                        'link': 'https://example.com/news/1',
                        'published': '2024-03-20T10:00:00Z',
                        'source': 'Economic Times'
                    }
                ],
                'timestamp': 1234567890
            }
    """
    cache_file = CACHE_DIR / f"{ticker}_news.json"
    if cache_file.exists():
        try:
            with open(cache_file, 'r') as f:
                data = json.load(f)
            if time.time() - data['timestamp'] < CACHE_DURATION:
                logger.info(f"Using cached news for {ticker}")
                return data
        except Exception as e:
            logger.error(f"Error reading news cache: {e}")
    return None

def save_news_to_cache(ticker: str, news_data: list) -> None:
    """
    Save news data to cache with timestamp.
    
    Args:
        ticker (str): The stock ticker symbol (e.g., 'RELIANCE.NS')
        news_data (list): List of news articles to cache
            Example:
            [
                {
                    'title': 'Reliance announces new investment',
                    'link': 'https://example.com/news/1',
                    'published': '2024-03-20T10:00:00Z',
                    'source': 'Economic Times'
                }
            ]
    """
    try:
        cache_file = CACHE_DIR / f"{ticker}_news.json"
        data = {
            'ticker': ticker,
            'news': news_data,
            'timestamp': time.time()
        }
        with open(cache_file, 'w') as f:
            json.dump(data, f)
    except Exception as e:
        logger.error(f"Error saving news to cache: {e}")

def get_stock_name(ticker: str) -> str:
    """Get company name from ticker with fallback to backup data"""
    try:
        stock = yf.Ticker(ticker)
        info = stock.info
        return info.get('longName', info.get('shortName', ticker.replace('.NS', '')))
    except:
        # Fallback to backup data
        if ticker in BACKUP_STOCK_DATA:
            return BACKUP_STOCK_DATA[ticker]['name']
        return ticker.replace('.NS', '')

def fetch_news(ticker: Optional[str] = None) -> List[Dict]:
    """Fetch news using NewsAPI"""
    try:
        if NEWS_API_KEY == "YOUR_API_KEY_HERE":
            logger.error("Please set your NewsAPI key first")
            return []
            
        # Add delay before request
        time.sleep(1)
        
        # Prepare query
        if ticker:
            stock_name = get_stock_name(ticker)
            query = f"{ticker.replace('.NS', '')} OR {stock_name}"
        else:
            query = "Indian stock market OR BSE OR NSE"
        
        # Make request
        params = {
            'q': query,
            'language': 'en',
            'sortBy': 'publishedAt',
            'pageSize': 10,
            'apiKey': NEWS_API_KEY
        }
        
        response = requests.get(NEWS_API_URL, params=params, timeout=15)
        response.raise_for_status()
        
        data = response.json()
        if data['status'] != 'ok':
            error_msg = data.get('message', 'Unknown error')
            logger.error(f"NewsAPI error: {error_msg}")
            if 'Invalid API key' in error_msg:
                logger.error("Please check your NewsAPI key")
            return []
        
        articles = data.get('articles', [])
        if not articles:
            logger.warning("No news articles found")
            return []
        
        news_list = []
        for article in articles:
            try:
                title = article.get('title', '').strip()
                if not title:
                    continue
                
                link = article.get('url', '')
                if not link:
                    continue
                
                source = article.get('source', {}).get('name', 'Unknown')
                
                news_list.append({
                    'title': title,
                    'link': link,
                    'source': source,
                    'timestamp': time.time()
                })
            except Exception as e:
                logger.error(f"Error parsing article: {e}")
                continue
        
        return news_list
        
    except Exception as e:
        logger.error(f"Error fetching news: {e}")
        return []

@mcp.tool()
def get_stock_news(ticker: str, source: str = "all") -> str:
    """
    Get latest news articles for a stock from multiple sources.
    
    Args:
        ticker (str): The stock ticker symbol (e.g., 'RELIANCE.NS')
        source (str): News source to fetch from
            Available sources:
            - 'all': Fetch from all available sources
            - 'alpha_vantage': Fetch from Alpha Vantage only
            - 'yahoo': Fetch from Yahoo Finance only
            
    Returns:
        str: JSON string containing news articles
            Example:
            {
                "ticker": "RELIANCE.NS",
                "news": [
                    {
                        "title": "Reliance announces new investment",
                        "link": "https://example.com/news/1",
                        "published": "2024-03-20T10:00:00Z",
                        "source": "Economic Times"
                    }
                ],
                "source": "all"
            }
    """
    try:
        # Validate source
        valid_sources = ['all', 'alpha_vantage', 'yahoo']
        if source not in valid_sources:
            return f"Invalid source. Use one of: {', '.join(valid_sources)}"
        
        # Check cache first
        cached_data = get_cached_news(ticker)
        if cached_data:
            return json.dumps(cached_data)
        
        # Fetch news based on source
        news_articles = []
        if source in ['all', 'alpha_vantage']:
            alpha_vantage_news = fetch_news_from_alpha_vantage(ticker)
            news_articles.extend(alpha_vantage_news)
            
        if source in ['all', 'yahoo']:
            yahoo_news = fetch_news_from_yahoo(ticker)
            news_articles.extend(yahoo_news)
        
        if not news_articles:
            return f"No news available for {ticker}"
        
        # Sort by published date
        news_articles.sort(key=lambda x: x['published'], reverse=True)
        
        # Prepare response
        result = {
            'ticker': ticker,
            'news': news_articles,
            'source': source
        }
        
        # Save to cache
        save_news_to_cache(ticker, news_articles)
        
        return json.dumps(result)
        
    except Exception as e:
        logger.error(f"Error in get_stock_news: {e}")
        return f"Error fetching news for {ticker}: {str(e)}"

@mcp.tool()
def get_market_news() -> str:
    """Get latest market news"""
    try:
        # Fetch fresh news
        news_list = fetch_news()
        
        if not news_list:
            return "No market news available at the moment. Please try again later."
        
        # Format results
        results = ["📈 Latest Market News:"]
        for i, news in enumerate(news_list[:10], 1):  # Show top 10 news items
            results.append(f"{i}. {news['title']}")
            results.append(f"   Source: {news['source']}")
            results.append(f"   Link: {news['link']}")
            results.append("")
        
        return "\n".join(results)
        
    except Exception as e:
        logger.error(f"Error in get_market_news: {e}")
        return "Error fetching market news. Please try again later."

def fetch_news_from_alpha_vantage(ticker: str) -> list:
    """
    Fetch news articles for a stock from Alpha Vantage API.
    
    Args:
        ticker (str): The stock ticker symbol (e.g., 'RELIANCE.NS')
        
    Returns:
        list: List of news articles with title, link, published date, and source
            Example:
            [
                {
                    'title': 'Reliance announces new investment',
                    'link': 'https://example.com/news/1',
                    'published': '2024-03-20T10:00:00Z',
                    'source': 'Economic Times'
                }
            ]
    """
    try:
        if ALPHA_VANTAGE_API_KEY == "YOUR_API_KEY_HERE":
            logger.error("Please set your Alpha Vantage API key first")
            return []
            
        # Remove .NS suffix for Alpha Vantage
        symbol = ticker.replace('.NS', '')
        
        # Make API request
        response = requests.get(
            f"https://www.alphavantage.co/query",
            params={
                "function": "NEWS_SENTIMENT",
                "tickers": symbol,
                "apikey": ALPHA_VANTAGE_API_KEY,
                "limit": 10
            },
            timeout=15
        )
        
        if response.status_code != 200:
            logger.error(f"Alpha Vantage API error: {response.status_code}")
            return []
            
        data = response.json()
        if "feed" not in data:
            logger.error("No news feed in Alpha Vantage response")
            return []
            
        # Process news articles
        news_articles = []
        for article in data["feed"]:
            try:
                # Check if required fields exist
                if not all(key in article for key in ['title', 'url', 'time_published', 'source']):
                    logger.warning(f"Skipping article due to missing fields: {article}")
                    continue
                
                news_articles.append({
                    "title": article["title"],
                    "link": article["url"],
                    "published": article["time_published"],
                    "source": article["source"]
                })
            except Exception as e:
                logger.error(f"Error processing Alpha Vantage article: {str(e)}")
                logger.debug(f"Article data: {article}")
                continue
                
        return news_articles
        
    except Exception as e:
        logger.error(f"Error fetching news from Alpha Vantage: {e}")
        return []

def fetch_news_from_yahoo(ticker: str) -> list:
    """
    Fetch news articles for a stock from Yahoo Finance.
    
    Args:
        ticker (str): The stock ticker symbol (e.g., 'RELIANCE.NS')
        
    Returns:
        list: List of news articles with title, link, published date, and source
            Example:
            [
                {
                    'title': 'Reliance announces new investment',
                    'link': 'https://finance.yahoo.com/news/1',
                    'published': '2024-03-20T10:00:00Z',
                    'source': 'Yahoo Finance'
                }
            ]
    """
    try:
        stock = yf.Ticker(ticker)
        news = stock.news
        
        if not news:
            return []
            
        # Process news articles
        news_articles = []
        for article in news:
            try:
                # Check if article has content
                if 'content' not in article:
                    continue
                    
                content = article['content']
                
                # Skip if not a story
                if content.get('contentType') != 'STORY':
                    continue
                
                # Get required fields
                title = content.get('title')
                if not title:
                    continue
                    
                # Get link from canonicalUrl or clickThroughUrl
                link = None
                if 'canonicalUrl' in content:
                    link = content['canonicalUrl'].get('url')
                elif 'clickThroughUrl' in content:
                    link = content['clickThroughUrl'].get('url')
                    
                if not link:
                    continue
                
                # Get published date
                published = content.get('pubDate') or content.get('displayTime')
                if not published:
                    published = datetime.now().isoformat()
                
                # Get source
                source = 'Unknown'
                if 'provider' in content:
                    source = content['provider'].get('displayName', 'Unknown')
                
                news_articles.append({
                    "title": title,
                    "link": link,
                    "published": published,
                    "source": source
                })
            except Exception as e:
                logger.error(f"Error processing Yahoo news article: {str(e)}")
                logger.debug(f"Article data: {article}")
                continue
                
        return news_articles
        
    except Exception as e:
        logger.error(f"Error fetching news from Yahoo: {e}")
        return []


if __name__ == "__main__":
    logger.info("Starting Stock News Server...")
    
    try:
        # Set up connection handling
        socket.setdefaulttimeout(30)
        
        # Start the server with stdio transport
        mcp.run(transport="stdio")
        
    except Exception as e:
        logger.error(f"Server initialization error: {e}")
        logger.error(traceback.format_exc())
        cleanup()
        sys.exit(1) 