#!/usr/bin/env python3
"""
IPTV Pro - Playlist Manager Module
===================================
Handles loading, parsing, importing and managing M3U/M3U8 playlists.
Features:
- Load from file or URL
- Duplicate detection
- Statistics tracking
- Progress callbacks for large imports
"""

import os
import re
from pathlib import Path
from typing import List, Dict, Optional, Tuple, Callable
from datetime import datetime


class PlaylistManager:
    """
    Professional M3U playlist manager
    
    Features:
    - Import from file (.m3u, .m3u8) or URL
    - Duplicate channel detection by URL/name
    - Progress callbacks for long imports
    - Statistics (channels found, valid streams, errors)
    """
    
    def __init__(self):
        self.channels: List[Dict] = []
        self.errors: List[str] = []
        self.stats = {
            'total_lines': 0,
            'channels_found': 0,
            'duplicates_removed': 0,
            'errors': 0
        }
    
    def import_file(self, filepath: str, progress_callback=None) -> Tuple[List[Dict], Dict]:
        """
        Import channels from M3U playlist file
        
        Args:
            filepath: Path to .m3u or .m3u8 file
            progress_callback: Function(line_number, total_lines, status) for progress
            
        Returns:
            (channels_list, stats_dict)
        """
        self.channels = []
        self.errors = []
        
        file_path = Path(filepath)
        
        if not file_path.exists():
            error_msg = f"File not found: {filepath}"
            self.errors.append(error_msg)
            print(error_msg)
            return [], {**self.stats, 'errors': 1}
        
        try:
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
                lines = f.readlines()
            
            self.stats['total_lines'] = len(lines)
            
            for i, line in enumerate(lines):
                line_num = i + 1
                
                # Call progress callback if provided
                if progress_callback:
                    try:
                        progress_callback(line_num, len(lines), "parsing")
                    except Exception as e:
                        print(f"Progress callback error: {e}")
                
                # Skip empty lines and comments
                stripped = line.strip()
                if not stripped or stripped.startswith('#'):
                    continue
                
                # Parse EXTINF line
                extinf_match = re.match(r'^#\s*EXTINF:\s*(\d+\.?\d*)?,?\s*(.*)', stripped)
                
                if extinf_match:
                    duration_str = extinf_match.group(1)
                    attrs_name = extinf_match.group(2)
                    
                    # Parse channel attributes (e.g., [group='Sports', category='Sport1'])
                    attrs_dict = self._parse_attributes(attrs_name)
                    
                    # Extract group and name from attributes and text
                    group = attrs_dict.get('group', '').strip() or 'General'
                    name = attrs_dict.get('name', '').strip()
                    logo = attrs_dict.get('logo', '').strip()
                    category = attrs_dict.get('category', 'General')
                    
                    # Skip if no valid channel info
                    if not name:
                        continue
                    
                    # Next line should be URL
                    url = None
                    
                    # Check next line for legacy format first
                    if i + 1 < len(lines):
                        next_line = lines[i + 1].strip()
                        if re.match(r'^https?://', next_line):
                            url = next_line
                    
                    # If no URL from next line, check pipe-separated format in the EXTINF attrs
                    if not url:
                        # Look for pipe-separated format like "name|http://url" in attrs
                        pipe_match = re.search(r'\|([^"\']*)$', attrs_name)
                        if pipe_match:
                            potential_url = pipe_match.group(1).strip()
                            if re.match(r'^https?://', potential_url):
                                url = potential_url
                    
                    # If still no URL, check for tvg-url attribute
                    if not url:
                        tvg_url_match = re.search(r'tvg-url=["\']([^"\']+)["\']', attrs_name)
                        if tvg_url_match:
                            url = tvg_url_match.group(1)
                    
                    # Fallback: extract any HTTP URL from the attributes (filter non-stream URLs)
                    if not url:
                        http_urls = re.findall(r'https?://[^\s"\'>]+', attrs_name)
                        if http_urls:
                            for candidate in reversed(http_urls):  # Try last URL first
                                # Filter out logo/image URLs and placeholder services
                                if 'placeholder' not in candidate.lower() and \
                                   ('via.placeholder' not in candidate.lower() or 
                                    'svg' not in candidate.lower()):
                                    url = candidate
                                    break
                    
                    # If still no valid URL found, skip this entry
                    if not url:
                        print(f"⚠ No valid URL found for channel: {name}")
                        
                        # Create channel dict
                        channel = {
                            'id': None,  # Will be assigned from database
                            'name': name.replace('|', ''),  # Remove pipe characters for display
                            'group': group,
                            'category': category or 'General',
                            'url': url,
                            'logo': logo,
                            'tvg_name': name,
                            'tvg_logo': logo,
                            'quality': 'HD' if 'hd' in name.lower() else 'SD',
                            'is_favorite': False,
                            'added_at': datetime.now().isoformat(),
                            'source': 'import'
                        }
                        
                        # Check for duplicates by URL
                        duplicate = self._check_duplicate(channel)
                        
                        if duplicate:
                            self.stats['duplicates_removed'] += 1
                            print(f"Duplicate found, skipping: {name}")
                        else:
                            self.channels.append(channel)
                            self.stats['channels_found'] += 1
            
            return self.channels, {
                'total_lines': self.stats['total_lines'],
                'channels_found': self.stats['channels_found'],
                'duplicates_removed': self.stats['duplicates_removed'],
                'errors': len(self.errors)
            }
            
        except Exception as e:
            error_msg = f"Error reading file {filepath}: {e}"
            self.errors.append(error_msg)
            print(error_msg)
            return [], {**self.stats, 'errors': 1}
    
    def import_url(self, url: str, timeout=30, progress_callback=None) -> Tuple[List[Dict], Dict]:
        """
        Import channels from M3U URL
        
        Args:
            url: URL of the IPTV playlist
            timeout: Request timeout in seconds
            progress_callback: Progress callback function
            
        Returns:
            (channels_list, stats_dict)
        """
        try:
            import requests
            from urllib.parse import urlparse
            
            response = requests.get(url, timeout=timeout)
            response.raise_for_status()
            
            # Parse content same as file import
            channels, stats = self._parse_content(response.text)
            
            return channels, {**stats, 'source': url}
            
        except requests.exceptions.RequestException as e:
            error_msg = f"Failed to fetch playlist from {url}: {e}"
            print(error_msg)
            return [], {'error': str(e)}
    
    def _parse_attributes(self, attrs_str: str) -> Dict:
        """Parse channel attributes from EXTINF line"""
        attrs_dict = {}
        
        # Try to find content between brackets [...] - modern format first
        bracket_match = re.search(r'\[(.*?)\]', attrs_str)
        
        if bracket_match:
            inner = bracket_match.group(1)
            
            # Parse group=XXX, category=YYY format (with quotes or no quotes)
            for attr in inner.split(','):
                attr = attr.strip()
                if '=' in attr:
                    key, value = attr.split('=', 1)
                    key = key.strip().strip("'\"")
                    value = value.strip().strip("'\"").strip('"')
                    attrs_dict[key] = value
        else:
            # Fallback: Parse space-separated key=value pairs (older format)
            # Example: tvg-name=Test News HD,tvg-logo=... group='News,Category=News
            for attr in attrs_str.split(','):
                attr = attr.strip()
                if '=' in attr:
                    try:
                        key, value = attr.split('=', 1)
                        key = key.strip().strip("'\"")
                        # Handle quoted values and various quote styles
                        value = value.strip()
                        if (value.startswith('"') and value.endswith('"')) or \
                           (value.startswith("'") and value.endswith("'")):
                            value = value[1:-1]  # Remove surrounding quotes
                        attrs_dict[key.strip()] = value.strip()
                    except ValueError:
                        pass
        
        return attrs_dict
    
    def _parse_content(self, content: str) -> Tuple[List[Dict], Dict]:
        """Parse playlist content (same logic as file import)"""
        channels = []
        self.channels = []
        self.errors = []
        self.stats = {'channels_found': 0, 'duplicates_removed': 0, 'errors': 0}
        
        lines = content.split('\n')
        
        for i, line in enumerate(lines):
            # Skip empty lines and comments
            stripped = line.strip()
            if not stripped or stripped.startswith('#'):
                continue
            
            # Parse EXTINF line
            extinf_match = re.match(r'^#\s*EXTINF:\s*(\d+\.?\d*)?,?\s*(.*)', stripped)
            
            if extinf_match:
                attrs_name = extinf_match.group(2)
                
                # Parse channel attributes
                attrs_dict = self._parse_attributes(attrs_name)
                
                group = attrs_dict.get('group', '').strip() or 'General'
                name = attrs_dict.get('name', '').strip()
                logo = attrs_dict.get('logo', '').strip()
                category = attrs_dict.get('category', 'General')
                
                # Try to get URL from next line OR from EXTINF attributes (pipe-separated)
                url = None
                next_line = lines[i + 1] if i + 1 < len(lines) else ''
                
                # First, try next line for URL - more flexible regex
                next_line_stripped = next_line.strip()
                if re.match(r'^https?:', next_line_stripped):
                    url = next_line_stripped
                
                # If no URL in next line, check EXTINF attributes (pipe-separated)
                if not url:
                    # Look for tvg-url="url" or url="url" pattern
                    url_match = re.search(r'(tvg-url|url)="([^"]*)"', attrs_name)
                    if url_match:
                        url = url_match.group(2)
                    
                    # Also check for pipe-separated URLs (format: name|http://...)
                    pipe_match = re.search(r',\s*([^,]+)$', name)
                    if pipe_match and not re.match(r'^https?:', name):
                        url = pipe_match.group(1).strip().strip('"').strip("'")
                
                # If still no URL found, extract from tvg-url with single quotes
                if not url:
                    single_quote_url = re.search(r"tvg-url=['\"]([^'\"]*)['\"]", attrs_name)
                    if single_quote_url:
                        url = single_quote_url.group(1)
                
                # Try to grab any http URL from the entire EXTINF line as last resort
                if not url:
                    http_urls = re.findall(r'https?://[^"\'\s>]+', stripped)
                    if http_urls and name and not url:
                        url = http_urls[-1]  # Take last URL found in attributes
                
                if url:
                    # Create channel dict
                    channel = {
                        'id': None,
                        'name': name.replace('|', ''),
                        'group': group,
                        'category': category or 'General',
                        'url': url,
                        'logo': logo,
                        'tvg_name': name,
                        'tvg_logo': logo,
                        'quality': 'HD' if 'hd' in name.lower() else 'SD',
                        'is_favorite': False,
                        'added_at': datetime.now().isoformat(),
                        'source': 'import'
                    }
                    
                    # Check for duplicates
                    duplicate = self._check_duplicate(channel)
                    
                    if duplicate:
                        self.stats['duplicates_removed'] += 1
                    else:
                        channels.append(channel)
                        self.stats['channels_found'] += 1
        
        return channels, {**self.stats}
    
    def _check_duplicate(self, channel: Dict) -> bool:
        """Check if channel is duplicate by URL or name+group"""
        for existing in self.channels:
            # Duplicate by exact URL
            if existing['url'] == channel['url']:
                return True
            
            # Also check by name+slug combination to prevent accidental duplicates
            slug = self._generate_slug(channel['name'])
            if existing['name'].lower() == channel['name'].lower() and \
               existing.get('group', '').lower() == (channel.get('group') or 'General').lower():
                # Only consider duplicate if URLs differ (typo in playlist)
                if existing['url'] != channel['url']:
                    print(f"Warning: Channel '{channel['name']}' has different URL from existing")
        
        return False
    
    def _generate_slug(self, name: str) -> str:
        """Generate a URL-friendly slug from channel name"""
        import unicodedata
        
        # Normalize unicode and convert to lowercase
        normalized = unicodedata.normalize('NFKD', name)
        
        # Remove accents and convert to ASCII
        ascii_name = ''.join(
            c for c in normalized 
            if ord(c) < 128
        )
        
        # Replace spaces and special characters with hyphens
        slug = re.sub(r'[^\w\-]', '-', ascii_name)
        
        # Remove leading/trailing hyphens
        return slug.strip('-')
    
    def get_statistics(self) -> Dict:
        """Get import statistics"""
        return {**self.stats, 'current_channels': len(self.channels)}
    
    def save_channels_to_database(self, db, channels: List[Dict] = None) -> int:
        """Save imported channels to database"""
        from database import get_database
        
        if not channels:
            channels = self.channels
        
        saved = 0
        duplicate = 0
        
        for channel in channels:
            try:
                cursor = db.conn.cursor()
                
                # Check if URL already exists (would be duplicate)
                cursor.execute(
                    'SELECT id FROM channels WHERE url = ?',
                    (channel['url'],)
                )
                
                if cursor.fetchone():
                    duplicate += 1
                    continue
                
                # Insert new channel
                cursor.execute('''
                    INSERT OR IGNORE INTO channels 
                    (name, slug, url, group_name, category_id, 
                     tvg_logo, tvg_name, quality, is_favorite, added_at, source)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    channel['name'],
                    self._generate_slug(channel['name']),
                    channel['url'],
                    channel['group'],
                    None,  # category_id - could be implemented later
                    channel.get('logo'),
                    channel['tvg_name'],
                    channel.get('quality', 'SD'),
                    0,  # not favorite
                    channel.get('added_at', datetime.now().isoformat()),
                    channel.get('source', 'import')
                ))
                
                if cursor.rowcount > 0:
                    saved += 1
                
            except sqlite3.IntegrityError as e:
                # Handle duplicate key error gracefully
                print(f"Duplicate detected during DB insert: {e}")
                duplicate += 1
            except Exception as e:
                print(f"Error saving channel: {e}")
        
        return saved
    
    def get_channels(self) -> List[Dict]:
        """Get currently loaded channels"""
        return self.channels.copy()
    
    def clear(self):
        """Clear all loaded channels"""
        self.channels = []
        self.errors = []
        self.stats = {'channels_found': 0, 'duplicates_removed': 0, 'errors': 0}
    
    def get_errors(self) -> List[str]:
        """Get list of import errors"""
        return self.errors.copy()


# Singleton instance for convenience
_manager = PlaylistManager()


def get_playlist_manager() -> PlaylistManager:
    """Get or create playlist manager singleton"""
    return _manager
