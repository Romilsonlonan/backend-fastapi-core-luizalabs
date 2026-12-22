import pytest

from app.modules.scraper.thesportsdb_service import (
    clubs_match,
    extract_best_photo_url,
    names_match,
    nationalities_match,
    normalize_text,
    select_best_player_photo,
)


class TestTheSportsDBMatching:
    def test_normalize_text_strips_accents_and_punctuation(self):
        assert normalize_text('Léo Jardim') == 'leo jardim'
        assert normalize_text('Atlético-MG') == 'atletico mg'
        assert normalize_text('  São   Paulo  ') == 'sao paulo'

    def test_clubs_match_handles_brazilian_aliases(self):
        assert clubs_match('Atlético-MG', 'Atlético Mineiro') is True
        assert clubs_match('Red Bull Bragantino', 'Bragantino') is True
        assert clubs_match('Vasco da Gama', 'Vasco') is True
        assert clubs_match('Flamengo', 'Palmeiras') is False

    def test_nationalities_match_accepts_pt_en_and_codes(self):
        assert nationalities_match('BRA', 'Brazil') is True
        assert nationalities_match('Brasil', 'Brazil') is True
        assert nationalities_match('Argentina', 'ARG') is True
        assert nationalities_match('Brazil', 'Argentina') is False

    def test_names_match_exact_and_token_subset(self):
        assert names_match('Léo Jardim', 'Leo Jardim') == (True, True)
        assert names_match('Pablo Vegetti', 'Pablo Ezequiel Vegetti') == (True, False)
        assert names_match('Rayan', 'Rayan Aït-Nouri') == (False, False)

    def test_extract_best_photo_url_prefers_cutout(self):
        payload = {
            'strCutout': 'https://r2.thesportsdb.com/images/media/player/cutout/abc.png',
            'strThumb': 'https://r2.thesportsdb.com/images/media/player/thumb/abc.jpg',
        }
        assert extract_best_photo_url(payload) == payload['strCutout']

        fallback = {'strCutout': '', 'strThumb': 'https://r2.thesportsdb.com/thumb.jpg'}
        assert extract_best_photo_url(fallback) == 'https://r2.thesportsdb.com/thumb.jpg'

    def test_select_best_player_photo_rejects_single_word_homonyms_from_other_clubs(self):
        candidates = [
            {
                'strPlayer': 'Rayan Aït-Nouri',
                'strTeam': 'Manchester City',
                'strSport': 'Soccer',
                'strNationality': 'Algeria',
                'strCutout': 'https://r2.thesportsdb.com/wrong.png',
            },
            {
                'strPlayer': 'Pedro',
                'strTeam': '_Retired Soccer',
                'strSport': 'Soccer',
                'strNationality': 'Spain',
                'strCutout': 'https://r2.thesportsdb.com/retired.png',
            },
        ]
        assert select_best_player_photo(candidates, 'Rayan', 'Vasco da Gama', 'Brazil') is None
        assert select_best_player_photo(candidates, 'Pedro', 'Flamengo', 'Brazil') is None

    def test_select_best_player_photo_accepts_exact_club_match(self):
        candidates = [
            {
                'strPlayer': 'Léo Jardim',
                'strTeam': 'Vasco da Gama',
                'strSport': 'Soccer',
                'strNationality': 'Brazil',
                'strCutout': 'https://r2.thesportsdb.com/leo-jardim.png',
            }
        ]
        url = select_best_player_photo(candidates, 'Léo Jardim', 'Vasco da Gama', 'Brazil')
        assert url == 'https://r2.thesportsdb.com/leo-jardim.png'

    def test_select_best_player_photo_allows_recent_transfer_with_matching_nationality(self):
        candidates = [
            {
                'strPlayer': 'Pablo Vegetti',
                'strTeam': 'Cerro Porteño',
                'strSport': 'Soccer',
                'strNationality': 'Argentina',
                'strCutout': 'https://r2.thesportsdb.com/vegetti.png',
            }
        ]
        url = select_best_player_photo(candidates, 'Pablo Vegetti', 'Vasco da Gama', 'Argentina')
        assert url == 'https://r2.thesportsdb.com/vegetti.png'

    def test_select_best_player_photo_ignores_non_soccer(self):
        candidates = [
            {
                'strPlayer': 'Léo Jardim',
                'strTeam': 'Vasco da Gama',
                'strSport': 'Basketball',
                'strNationality': 'Brazil',
                'strCutout': 'https://r2.thesportsdb.com/bball.png',
            }
        ]
        assert select_best_player_photo(candidates, 'Léo Jardim', 'Vasco da Gama', 'Brazil') is None
