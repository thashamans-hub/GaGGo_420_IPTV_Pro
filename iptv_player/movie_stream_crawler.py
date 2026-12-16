"""
Movie Stream Crawler - Söker efter nya films streams online
Söker: streaming sajter, torrent listor, m3u8 kataloger, GitHub repos med movies
"""
import re
import requests
from bs4 import BeautifulSoup

class MovieStreamCrawler:
    """Crawler för att hitta gratis films streams"""

    def __init__(self):
        self.movie_keywords = [
            'free movie watch online', 'stream free movies 2024',
            'movie server list', 'openload movies m3u8', 'streamhub movies',
            'vidoza movie stream', 'mycloudfilm movies', 'vudu public domain'
        ]

        self.excluded_patterns = [
            r'login', r'register', r'download.*?\.torrent', r'blocked',
            r'age.*verification', r'scrobble'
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
            r'stream.*?http[s]?://[^"\'\s>]+',         # Stream länkar
        ]

        for pattern in patterns:
            found = re.findall(pattern, content, re.I)
            streams.extend([u for u in found if not any(p in u.lower() for p in self.excluded_patterns)])

        return streams

    def search_movies(self):
        """Sök efter nya filmströmmar"""
        import random

        query = random.choice(self.movie_keywords)
        print(f"🎬 Searching for movies: {query}")

        # Söksidor för gratis filmer
        sources = [
            'https://github.com/xbmc/streams',           # GitHub streams
            'https://pastebin.com/search/m3u8',          # Pastebin m3u8
            'https://github.com/tvheadend/cinema',       # OpenSource cinema lists
            'https://raw.githubusercontent.com/nestedstuff/TVHeadendCinema/master/movies/movies.iptv',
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
                    if 'movies' in stream.lower() or '.mp4' in stream or '.m3u8' in stream:
                        all_streams.append(stream)

            except Exception as e:
                print(f"  Error on {source}: {e}")

        return list(set(all_streams))


if __name__ == "__main__":
    crawler = MovieStreamCrawler()
    streams = crawler.search_movies()
    print(f"\nFound {len(streams)} movie streams")
