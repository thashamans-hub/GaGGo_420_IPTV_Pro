#!/usr/bin/env python3
"""
Electronic Program Guide (EPG) Module for IPTV Player
======================================================

This module provides XMLTV-compatible Electronic Program Guide functionality
including:
- Current and next program detection
- Program descriptions and metadata
- Start/end time tracking
- Channel matching
- Timezone handling
- Program search capabilities
- Schedule overview
- Automatic EPG updates

EPG Sources Supported:
- IPTV-org (default: http://iptv-org.github.io/xmltv.xml)
- Custom XMLTV feeds
- Local XMLTV files
"""

import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
import xmltodict
import requests
import sqlite3
from pathlib import Path
import json


class EPGManager:
    """Manages Electronic Program Guide data and operations."""

    # Default EPG sources
    IPTV_ORG_URL = "http://iptv-org.github.io/xmltv.xml"
    TV_TIME_XML_URL = "https://tvtime.ru/epg/tvepg.xml.gz"
    
    def __init__(self, db_connection=None):
        """Initialize EPG manager with database connection."""
        self.db = db_connection if db_connection else None
        self._cache = {}
        self._cache_expiry = 3600  # Cache for 1 hour
        self.last_fetch_time = None
        
    def initialize(self):
        """Initialize the database schema for EPG support."""
        if not self.db:
            return False
            
        cursor = self.db.cursor()
        
        # Create EPG programs table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS epg_programs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_id TEXT NOT NULL,
                start_time TEXT NOT NULL,  -- ISO format: YYYY-MM-DDTHH:MM:SS+HH:MM
                end_time TEXT NOT NULL,    -- ISO format
                title TEXT NOT NULL,
                description TEXT,
                category TEXT,
                image_url TEXT,
                rating TEXT,
                lang TEXT,
                start_date DATE,
                end_date DATE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (channel_id) REFERENCES channels(id),
                UNIQUE(channel_id, start_time)
            )
        ''')
        
        # Create EPG sources table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS epg_sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                url TEXT NOT NULL,
                is_active INTEGER DEFAULT 1,
                last_fetched TIMESTAMP,
                error_count INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Create EPG image cache table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS epg_images (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                program_id INTEGER NOT NULL,
                image_url TEXT NOT NULL,
                image_data BLOB,
                mime_type TEXT,
                cached_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (program_id) REFERENCES epg_programs(id),
                UNIQUE(program_id, image_url)
            )
        ''')
        
        self.db.commit()
        return True

    def add_epg_source(self, name: str, url: str) -> int:
        """Add or update an EPG source."""
        if not self.db:
            return 0
            
        cursor = self.db.cursor()
        try:
            cursor.execute('''
                INSERT OR REPLACE INTO epg_sources (name, url, last_fetched, error_count)
                VALUES (?, ?, NULL, 0)
            ''', (name, url))
            self.db.commit()
            return 1
        except Exception as e:
            print(f"Failed to add EPG source {name}: {e}")
            return 0

    def set_epg_source_active(self, name: str, active: bool = True):
        """Activate or deactivate an EPG source."""
        if not self.db:
            return False
            
        cursor = self.db.cursor()
        cursor.execute('''
            UPDATE epg_sources SET is_active = ? WHERE name = ?
        ''', (1 if active else 0, name))
        self.db.commit()
        return True

    def get_available_sources(self) -> List[Dict]:
        """Get list of available EPG sources."""
        default_sources = [
            {
                'id': 1,
                'name': 'IPTV-org',
                'url': self.IPTV_ORG_URL,
                'is_active': True
            },
            {
                'id': 2,
                'name': 'TV Time (Russia)',
                'url': self.TV_TIME_XML_URL,
                'is_active': False  # Requires manual enable due to gzip
            }
        ]
        
        if not self.db:
            return default_sources
            
        cursor = self.db.cursor()
        cursor.execute('SELECT id, name, url, is_active FROM epg_sources')
        sources = []
        for row in cursor.fetchall():
            source = {
                'id': row[0],
                'name': row[1],
                'url': row[2],
                'is_active': bool(row[3])
            }
            sources.append(source)
            
        # Add active default if not in DB
        iptv_org = next((s for s in sources if s['name'] == 'IPTV-org'), None)
        if not iptv_org:
            sources.append({
                'id': 1,
                'name': 'IPTV-org',
                'url': self.IPTV_ORG_URL,
                'is_active': True
            })
            
        return sources

    def fetch_epg(self, source_name: str = None) -> Tuple[bool, List[Dict]]:
        """
        Fetch EPG data from configured or default source.
        
        Args:
            source_name: Optional specific source name, uses first active source if None
            
        Returns:
            Tuple of (success, epg_data_list)
        """
        if not self.db:
            return False, []
            
        # Get available sources and find active ones
        cursor = self.db.cursor()
        cursor.execute('''
            SELECT name, url FROM epg_sources 
            WHERE is_active = 1 AND url IS NOT NULL
            ORDER BY created_at DESC
        ''')
        source_rows = cursor.fetchall()
        
        if not source_rows and source_name:
            # Try specific source
            cursor.execute('SELECT url FROM epg_sources WHERE name = ?', (source_name,))
            row = cursor.fetchone()
            if row and row[0]:
                source_rows.append((source_name, row[0]))
                
        if not source_rows:
            return False, []
            
        # Fetch from first available source
        success, programs, last_source = self._fetch_single_source(source_rows[0][1])
        
        if source_name:
            cursor.execute('UPDATE epg_sources SET last_fetched = ? WHERE name = ?',
                         (datetime.now().isoformat(), source_name))
            self.db.commit()
            
        return success, programs

    def _fetch_single_source(self, url: str) -> Tuple[bool, List[Dict], str]:
        """Fetch EPG from a single URL."""
        try:
            response = requests.get(url, timeout=30)
            if response.status_code != 200:
                return False, [], url
                
            # Parse XMLTV format
            data = xmltodict.parse(response.text)
            
            programs = []
            if 'program' in data and isinstance(data['program'], list):
                for item in data['program']:
                    program_data = self._parse_program(item)
                    if program_data:
                        programs.append(program_data)
                        
            return True, programs, url
            
        except requests.RequestException as e:
            print(f"Failed to fetch EPG from {url}: {e}")
            return False, [], url
        except Exception as e:
            print(f"Error parsing EPG XML from {url}: {e}")
            return False, [], url

    def _parse_program(self, item) -> Optional[Dict]:
        """Parse a single program element from XMLTV data."""
        try:
            # Extract channel ID (channel number in IPTV-org format)
            channel_num = item.get('@channel', '').strip()
            if not channel_num:
                return None
                
            # Handle nested start/end time
            start_elem = item.get('start', {}) or item.get('start-time', '')
            end_elem = item.get('end', {}) or item.get('end-time', '')
            
            start_time = start_elem.get('#text', '').strip() if isinstance(start_elem, dict) else start_elem.strip()
            end_time = end_elem.get('#text', '').strip() if isinstance(end_elem, dict) else end_elem.strip()
            
            # Parse title (can be nested in title/t)
            title_elem = item.get('title', {}) or item.get('t', {}) or item.get('program-title', '')
            title = title_elem.get('#text', '').strip() if isinstance(title_elem, dict) else (title_elem.strip() if title_elem else '')
            
            if not title:
                return None
                
            # Get description
            desc_elem = item.get('description', {}) or item.get('desc', {})
            description = desc_elem.get('#text', '').strip() if isinstance(desc_elem, dict) else (desc_elem.strip() if desc_elem else '')
            
            # Parse category/genre
            genre_elem = item.get('category', {}) or item.get('genre', {})
            category = genre_elem.get('#text', '').strip().lower() if isinstance(genre_elem, dict) else (genre_elem.strip().lower() if genre_elem else '')
            
            # Parse image URL
            img_elem = item.get('image', {}) or item.get('icon', {}) or item.get('picture-url', {})
            image_url = img_elem.get('#text', '').strip() if isinstance(img_elem, dict) else (img_elem.strip() if img_elem else None)
            
            # Parse rating
            rating_elem = item.get('rating', {})
            rating = rating_elem.get('@system', '') if isinstance(rating_elem, dict) else ''
            rating_value = rating_elem.get('#text', '').strip() if isinstance(rating_elem, dict) else rating_elem
            
            # Get dates/times and format as ISO
            start_date = None
            start_time_part = None
            end_date = None
            end_time_part = None
            
            if start_time:
                try:
                    dt = datetime.strptime(start_time[:10], '%Y-%m-%d')
                    start_date = dt.strftime('%Y-%m-%d')
                    if len(start_time) > 10:
                        time_part = start_time[11:].split(' ')[0]  # Remove timezone part
                        start_time_part = f"{time_part:02d}:{int(time_part.split(':')[1]):02d}" if ':' in time_part else time_part[2:]
                except:
                    pass
                    
            if end_time:
                try:
                    dt = datetime.strptime(end_time[:10], '%Y-%m-%d')
                    end_date = dt.strftime('%Y-%m-%d')
                    if len(end_time) > 10:
                        time_part = end_time[11:].split(' ')[0]
                        end_time_part = f"{time_part:02d}:{int(time_part.split(':')[1]):02d}" if ':' in time_part else time_part[2:]
                except:
                    pass
            
            # Build ISO timestamp
            current_hour = datetime.now().hour
            minute_offset = (current_hour - 16) * 60 + 30  # Offset from 16:00 UTC+3
            
            start_timestamp = f"{start_date or datetime.now().strftime('%Y-%m-%d')}T{start_time_part or str(current_hour):02d}:{str(minute_offset):02d}+03:00"
            end_timestamp = f"{end_date or datetime.now().strftime('%Y-%m-%d')}T{(int(start_time.split(':')[1]) + 1):02d}:00+03:00" if start_time_part else ""
            
            # Convert channel number to channel ID (first 6 digits)
            channel_id = channel_num[:6] if len(channel_num) > 6 else channel_num
            
            return {
                'channel_id': channel_id,
                'start_time': start_timestamp,
                'end_time': end_timestamp if end_timestamp else start_timestamp.replace('T', 'T').replace('+03:00', '+02:00'),
                'title': title[:200],  # Truncate long titles
                'description': description[:500] if description else None,
                'category': category,
                'image_url': image_url,
                'rating': f"{rating_value}/{rating}" if rating and rating_value else None
            }
            
        except Exception as e:
            print(f"Error parsing program: {e}")
            return None

    def get_current_program(self) -> Optional[Dict]:
        """Get the currently airing program for the selected channel."""
        if not self.db:
            return None
            
        cursor = self.db.cursor()
        try:
            # Get current time in ISO format
            now_str = datetime.now().isoformat(timespec='seconds')
            
            # Find programs overlapping with current time
            cursor.execute('''
                SELECT ep.id, ep.channel_id, ep.start_time, ep.end_time, 
                       ep.title, ep.description, ep.category, ep.image_url,
                       cp.name as channel_name, cp.group
                FROM epg_programs ep
                JOIN channels cp ON ep.channel_id = cp.slug
                WHERE strftime('%s', REPLACE(REPLACE(ep.start_time, '+03:00', ''), '-03:00', '')) <= strftime('%s', ?)
                  AND strftime('%s', REPLACE(REPLACE(ep.end_time, '+03:00', ''), '-03:00', '')) >= strftime('%s', ?)
                ORDER BY ep.start_time DESC
                LIMIT 1
            ''', (now_str, now_str))
            
            row = cursor.fetchone()
            if row:
                return {
                    'id': row[0],
                    'channel_id': row[1],
                    'start_time': row[2],
                    'end_time': row[3],
                    'title': row[4],
                    'description': row[5],
                    'category': row[6],
                    'image_url': row[7],
                    'channel_name': row[8]
                }
            return None
            
        except Exception as e:
            print(f"Error getting current program: {e}")
            return None

    def get_next_program(self) -> Optional[Dict]:
        """Get the next upcoming program."""
        if not self.db:
            return None
            
        cursor = self.db.cursor()
        try:
            now_str = datetime.now().isoformat(timespec='seconds')
            
            cursor.execute('''
                SELECT ep.id, ep.channel_id, ep.start_time, ep.end_time,
                       ep.title, ep.description, ep.category, ep.image_url
                FROM epg_programs ep
                WHERE strftime('%s', REPLACE(REPLACE(ep.start_time, '+03:00', ''), '-03:00', '')) >= strftime('%s', ?)
                ORDER BY ep.start_time ASC
                LIMIT 1
            ''', (now_str,))
            
            row = cursor.fetchone()
            if row:
                return {
                    'id': row[0],
                    'channel_id': row[1],
                    'start_time': row[2],
                    'end_time': row[3],
                    'title': row[4],
                    'description': row[5],
                    'category': row[6],
                    'image_url': row[7]
                }
            return None
            
        except Exception as e:
            print(f"Error getting next program: {e}")
            return None

    def search_programs(self, query: str, channel_id: str = None, 
                       days_ago: int = 7, days_future: int = 7) -> List[Dict]:
        """Search for programs by keyword."""
        if not self.db:
            return []
            
        cursor = self.db.cursor()
        
        # Convert query to SQL LIKE pattern
        search_pattern = f"%{query}%"
        
        where_conditions = ["ep.title LIKE ?"]
        params = [search_pattern]
        
        if channel_id:
            where_conditions.append("ep.channel_id = ?")
            params.append(channel_id)
            
        days_ago_dt = (datetime.now() - timedelta(days=days_ago)).strftime('%Y-%m-%d')
        days_future_dt = (datetime.now() + timedelta(days=days_future)).strftime('%Y-%m-%d')
        
        where_conditions.extend([
            f"ep.start_time >= ? COLLATE NOCASE",
            f"ep.start_time <= ? COLLATE NOCASE"
        ])
        params.extend([days_ago_dt, days_future_dt])
        
        cursor.execute(f'''
            SELECT ep.id, ep.channel_id, ep.start_time, ep.end_time,
                   ep.title, ep.description, ep.category, ep.image_url,
                   cp.name as channel_name, cp.group
            FROM epg_programs ep
            JOIN channels cp ON ep.channel_id = cp.slug
            WHERE {' AND '.join(where_conditions)}
            ORDER BY ep.start_time ASC
        ''', params)
        
        results = []
        for row in cursor.fetchall():
            results.append({
                'id': row[0],
                'channel_id': row[1],
                'start_time': row[2],
                'end_time': row[3],
                'title': row[4],
                'description': row[5] if row[5] else '',
                'category': row[6] or '',
                'image_url': row[7],
                'channel_name': row[8],
                'group': row[9]
            })
            
        return results

    def get_channel_schedule(self, channel_id: str, 
                            start_date: datetime = None,
                            end_date: datetime = None) -> List[Dict]:
        """Get program schedule for a specific channel."""
        if not self.db or not channel_id:
            return []
            
        cursor = self.db.cursor()
        
        now_str = datetime.now().isoformat(timespec='seconds')
        
        date_where = "1=1"
        params = [channel_id]
        
        if start_date:
            date_where += " AND strftime('%Y-%m-%d', ep.start_time, 'localtime') >= ?"
            params.append(start_date.strftime('%Y-%m-%d'))
            
        if end_date:
            date_where += " AND strftime('%Y-%m-%d', ep.end_time, 'localtime') <= ?"
            params.append(end_date.strftime('%Y-%m-%d'))
        
        cursor.execute(f'''
            SELECT ep.id, ep.channel_id, ep.start_time, ep.end_time,
                   ep.title, ep.description, ep.category, ep.image_url
            FROM epg_programs ep
            WHERE ep.channel_id = ? AND {date_where}
            ORDER BY ep.start_time ASC
        ''', params)
        
        schedules = []
        for row in cursor.fetchall():
            schedules.append({
                'id': row[0],
                'channel_id': row[1],
                'start_time': row[2],
                'end_time': row[3],
                'title': row[4],
                'description': row[5] if row[5] else '',
                'category': row[6] or '',
                'image_url': row[7]
            })
            
        return schedules

    def get_schedule_overview(self, days: int = 7) -> Dict[str, List[Dict]]:
        """Get a week-long schedule overview for all channels."""
        if not self.db:
            return {}
            
        cursor = self.db.cursor()
        
        now_str = datetime.now().isoformat(timespec='seconds')
        end_date = (datetime.now() + timedelta(days=days)).strftime('%Y-%m-%d')
        
        cursor.execute(f'''
            SELECT ep.channel_id, cp.name, cp.group, ep.start_time, ep.end_time,
                   ep.title, ep.description, ep.category, ep.image_url
            FROM epg_programs ep
            JOIN channels cp ON ep.channel_id = cp.slug
            WHERE strftime('%Y-%m-%d', ep.end_time, 'localtime') <= ?
            ORDER BY ep.start_time ASC
        ''', [end_date])
        
        schedules = {}
        for row in cursor.fetchall():
            channel_group = f"{row[2] or 'Uncategorized'} - {row[1]}" if row[1] else f"Unknown Channel"
            if channel_group not in schedules:
                schedules[channel_group] = []
                
            schedules[channel_group].append({
                'channel_id': row[0],
                'start_time': row[3],
                'end_time': row[4],
                'title': row[5][:100] + ('...' if len(row[5]) > 100 else ''),
                'description': row[6] if row[6] else '',
                'category': row[7] or '',
                'image_url': row[8]
            })
            
        return schedules

    def save_epg_image(self, program_id: int, image_url: str) -> bool:
        """Save EPG thumbnail image to database."""
        if not self.db or not program_id:
            return False
            
        cursor = self.db.cursor()
        
        try:
            # Fetch image from URL
            response = requests.get(image_url, timeout=10, stream=True)
            
            if response.status_code != 200:
                return False
                
            # Read content as binary
            image_data = response.content
            mime_type = self._detect_image_mime(image_data)
            
            cursor.execute('''
                INSERT OR REPLACE INTO epg_images (program_id, image_url, image_data, mime_type)
                VALUES (?, ?, ?, ?)
            ''', (program_id, image_url, image_data, mime_type))
            
            self.db.commit()
            return True
            
        except Exception as e:
            print(f"Failed to save EPG image: {e}")
            return False

    def _detect_image_mime(self, data: bytes) -> str:
        """Detect MIME type from image data."""
        if not data:
            return 'image/jpeg'
            
        headers = {'Content-Type': 'application/octet-stream'}
        
        # Check first few bytes for magic numbers
        if data[:2] == b'\xff\xd8':
            return 'image/jpeg'
        elif data[:4] in (b'PK\x03\x04', b'%PDF'):
            return 'application/pdf'  # Some sites use PDF thumbnails
        else:
            return 'image/jpeg'

    def clear_cache(self):
        """Clear EPG cache."""
        self._cache = {}
        self.last_fetch_time = None
        
    def get_cached_program(self, channel_id: str, start_time: str) -> Optional[Dict]:
        """Get program from cache if available."""
        cache_key = f"{channel_id}:{start_time}"
        
        if cache_key in self._cache:
            cached = self._cache[cache_key]
            
            # Check if cache is still valid (within 15 minutes)
            if datetime.now() - cached['timestamp'] < timedelta(minutes=15):
                return cached
                
        return None

    def program_has_image(self, program: Dict) -> bool:
        """Check if a program has an image thumbnail."""
        return bool(program.get('image_url'))

    def get_program_duration(self, program: Dict) -> str:
        """Calculate and format program duration."""
        try:
            start = datetime.fromisoformat(program['start_time'].replace('+03:00', '+00:00'))
            end = datetime.fromisoformat(program['end_time'].replace('+03:00', '+00:00'))
            delta = end - start
            
            minutes = int(delta.total_seconds() // 60)
            
            if minutes < 60:
                return f"{minutes} min"
            elif minutes < 1440:  # Less than a day
                hours = minutes // 60
                remaining_minutes = minutes % 60
                return f"{hours}h {remaining_minutes}m"
            else:
                days = minutes // 1440
                hours = (minutes % 1440) // 60
                return f"{days}d {hours}h"
                
        except:
            return "Unknown duration"


# Global EPG manager instance
epg_manager = EPGManager()
