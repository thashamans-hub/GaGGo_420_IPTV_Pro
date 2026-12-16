#!/usr/bin/env python3
"""
IPTV Pro - Playlist Parser Module
==================================
Professional M3U/XML playlist parsing with error handling and validation.
"""

import sys
import os
import re
from pathlib import Path
from typing import List, Dict, Optional, Set, Tuple
from bs4 import BeautifulSoup
from urllib.parse import urljoin


class ParseError(Exception):
    """Exception raised for parsing errors"""
    pass


class PlaylistParser:
    """Parse M3U and XSPF playlists into structured channel list"""
    
    # Regex patterns for common playlist formats
    _M3U_PATTERN = re.compile(
        r'^#\s*EXTINF:[\d:, ]+,?(\s*\[([^\]]*)\])?,?\s*(.*)$',
        re.MULTILINE
    )
    _TSID_PATTERN = re.compile(r'tsid="([^"]*)"')
    
    def __init__(self):
        self.cache: Dict[str, List[Dict]] = {}
        self.errors: List[str] = []
    
    def parse_file(self, filepath: str) -> Tuple[List[Dict], bool]:
        """Parse M3U playlist file"""
        try:
            with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()
            
            channels = self._parse_content(content)
            return channels, len(self.errors) == 0
            
        except Exception as e:
            self.errors.append(f"Parse error in {filepath}: {e}")
            return [], False
    
    def parse_url(self, url: str) -> Tuple[List[Dict], bool]:
        """Parse M3U from URL"""
        try:
            import requests
            
            response = requests.get(url, timeout=15)
            response.raise_for_status()
            
            channels = self._parse_content(response.text)
            return channels, len(self.errors) == 0
            
        except Exception as e:
            self.errors.append(f"Error fetching URL {url}: {e}")
            return [], False
    
    def _parse_content(self, content: str) -> List[Dict]:
        """Parse playlist content"""
        channels = []
        
        # Try BeautifulSoup approach for modern M3U playlists
        try:
            soup = BeautifulSoup(content, 'lxml')
            
            # Handle XSPF format
            if soup.find('playList'):
                return self._parse_xspf(soup)
            
            # Handle standard M3U
            lines = content.split('\n')
            current_channel = None
            
            for line in lines:
                line = line.strip()
                
                # EXTINF line with channel info
                if line.startswith('#EXTINF:'):
                    extinf_data = self._parse_extinf(line)
                    
                    if extinf_data:
                        logo = extinf_data.get('logo')
                        
                        current_channel = {
                            'name': extinf_data.get('name', ''),
                            'group': extinf_data.get('group', 'Uncategorized'),
                            'url': '',
                            'logo': logo,
                            'tvg_name': extinf_data.get('name'),
                            'tvg_logo': logo,
                            'category': extinf_data.get('category', 'General')
                        }
                        
                # URL line
                elif current_channel and line.startswith('http'):
                    if current_channel:
                        current_channel['url'] = line
                    
                        # Validate and add channel
                        if current_channel['name'] and current_channel['url']:
                            channels.append(current_channel)
                    
                        current_channel = None
        
        except Exception as e:
            self.errors.append(f"BeautifulSoup parse error: {e}")
        
        return channels
    
    def _parse_extinf(self, line: str) -> Optional[Dict]:
        """Parse EXTINF attributes"""
        try:
            # Extract attributes from brackets
            group_match = re.search(r'\[(.*?)\]', line)
            
            data = {}
            
            if group_match:
                attrs_str = group_match.group(1)
                for attr in attrs_str.split(','):
                    if '=' in attr:
                        key, value = attr.strip().split('=', 1)
                        data[key.strip()] = value.strip()
            
            # Parse name (after , or space after attributes)
            parts = line.split(',', 1)
            rest = parts[1] if len(parts) > 1 else ''
            
            # Remove any remaining bracket attributes
            rest = re.sub(r'\[[^\]]*\]', '', rest)
            
            # Split into group and name
            parts = rest.strip().split(maxsplit=1)
            
            if len(parts) >= 2:
                data['group'] = parts[0].strip()
                data['name'] = parts[1].strip()
            
            return data
            
        except Exception:
            return None
    
    def _parse_xspf(self, soup) -> List[Dict]:
        """Parse XSPF format"""
        channels = []
        
        media_nodes = soup.find_all('media')
        
        for media in media_nodes:
            title = media.find('title').text.strip() if media.find('title') else ''
            
            # Extract extension attributes (category, logo, etc.)
            attrs = {}
            ext_attrs = media.get('extList', [])
            
            for ext in ext_attrs:
                attr_name = ext.get('attr', '')
                attr_value = ext.get('value', '')
                if attr_name and attr_value:
                    attrs[attr_name] = attr_value
            
            # Find content URL
            media_refs = media.find_all('ref')
            url = media_refs[0].get('media', '').split('"')[1] if media_refs else ''
            
            if title and url:
                channels.append({
                    'name': title,
                    'group': attrs.get('category', 'General'),
                    'url': url,
                    'logo': attrs.get('logo')
                })
        
        return channels
    
    def get_errors(self) -> List[str]:
        """Get parsing errors"""
        return self.errors.copy()
    
    def clear_cache(self):
        """Clear parse cache"""
        self.cache.clear()
        self.errors.clear()


class PlaylistValidator:
    """Validate playlist integrity and channel URLs"""
    
    @staticmethod
    def validate_url(url: str) -> Tuple[bool, str]:
        """Validate stream URL"""
        try:
            from urllib.parse import urlparse
            
            parsed = urlparse(url)
            
            if not parsed.scheme or not parsed.netloc:
                return False, "Invalid URL format"
            
            # Check for streaming protocols
            valid_schemes = ['http', 'https', 'mms', 'rtmp', 'rtsps']
            
            if parsed.scheme.lower() not in valid_schemes:
                return False, f"Unsupported scheme: {parsed.scheme}"
            
            # Basic reachability check (could be enhanced)
            return True, ""
            
        except Exception as e:
            return False, str(e)


# Export API
__all__ = ['ParseError', 'PlaylistParser', 'PlaylistValidator']
