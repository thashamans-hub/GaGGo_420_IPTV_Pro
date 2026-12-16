"""
TV Show Stream Crawler - Söker efter nya serieströmmar online
Söker: streaming sajter, torrent listor, m3u8 kataloger med senaste säsonger
"""
import re
import requests
from bs4 import BeautifulSoup

class TVShowStreamCrawler:
    """Crawler för att hitta gratis seriestrommar"""

    def __init__(self):
        self.tv_keywords = [
            'free tv shows online', 'watch free series',
            'tv show stream m3u8', 'serien streaming gratis',
            'binge tv series list', 'netflix public domain',
            'hulu free movies', 'crackle tv shows'
        ]

        self.excluded_patterns = [
            r'login', r'register', r'premium.*required', r'subscription.*required',
            r'blocked', r'age.*verification', r'scrobble', r'torrent.*download'
        ]

        # Populära serier att söka efter
        self.popular_series = [
            'stranger things', 'the Mandalorian', 'house of dragons',
            'brooklyn nine-nine', 'the good place', 'friends',
            'big bang theory', 'game of thrones', 'black mirror'
        ]

    def fetch_page(self, url, timeout=10):
        """Hämta sidans innehåll"""
        try:
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'
            }
            response = requests.get(url, headers=headers, timeout=timeout)
            return response.text
        except Exception as e:
            print(f"❌ Error fetching {url}: {e}")
            return ''

    def extract_streams(self, content):
        """Extractera stream-URLs från innehåll"""
        streams = []

        # Sök efter m3u8 och strömningslänkar
        patterns = [
            r'https?://[^\s"\'<>]+\.m3u8(?:\?\S+)?',  # M3U8 filer
            r'https?://[^\s"\'<>]+\.mp4(?:\?\S+)?',   # MP4 filer
            r'https?://[^\s"\'<>]+\.ts(?:\?\S+)?',    # TS segment
            r'https?://[^\s"\'<>]+\.webm(?:\?\S+)?',  # WebM format
        ]

        for pattern in patterns:
            found = re.findall(pattern, content, re.I)
            streams.extend([u for u in found if not any(p in u.lower() for p in self.excluded_patterns)])

        return streams

    def search_tv_shows(self):
        """Sök efter nya serieströmmar"""
        import random

        query = random.choice(self.tv_keywords)
        print(f"📺 Searching for TV shows: {query}")

        # Källor för gratis streaming
        sources = [
            'https://github.com/xbmc/streams',           # GitHub streams repo
            'https://pastebin.com/search/tv/m3u8',       # Pastebin TV m3u8
            'https://github.com/tvheadend/cinema',       # OpenSource cinema lists
            'https://raw.githubusercontent.com/nestedstuff/TVHeadendCinema/master/tv/tv.iptv'
        ]

        all_streams = []
        for source in sources:
            try:
                response = requests.get(source, timeout=10)
                content = response.text

                # Extrahera streams
                streams = self.extract_streams(content)

                # Unikatifiera och lägg till
                for stream in set(streams):
                    if 'tv' in stream.lower() or 'show' in stream.lower() or '.m3u8' in stream:
                        all_streams.append(stream)

            except Exception as e:
                print(f"  Error on {source}: {e}")

        return list(set(all_streams))

    def search_popular_series(self):
        """Sök efter specifika populära serier"""
        streams = []

        for series in self.popular_series[:3]:  # Börja med några få populära
            try:
                search_url = f'https://github.com/search?q=m3u8+site:github.com+{series}'
                content = self.fetch_page(search_url)

                found = re.findall(r'https?://[^\s"\'<>]+\.m3u8(?:\?\S+)?', content, re.I)
                streams.extend(set(found))

            except Exception as e:
                print(f"  Error searching for {series}: {e}")

        return list(set(streams))


if __name__ == "__main__":
    crawler = TVShowStreamCrawler()
    tv_streams = crawler.search_tv_shows()
    popular = crawler.search_popular_series()

    all_streams = set(tv_streams + popular)
    print(f"\nFound {len(all_streams)} TV show streams")

