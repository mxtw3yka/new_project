import pytest
from unittest.mock import patch, mock_open
import json
from feedback.log_feedback import FeedbackLogger
from datetime import datetime

class TestFeedback:
    def test_init_dir(self, tmp_path):
        log_dir = tmp_path / 'feedback_test'
        with patch('pathlib.Path.mkdir') as mock_mkdir:
            FeedbackLogger(str(log_dir))
            mock_mkdir.assert_called_once_with(parents=True, exist_ok=True)
    
    @pytest.mark.asyncio
    async def test_valid_json_feedback(self, tmp_path):
        logger = FeedbackLogger(str(tmp_path))
        test_data = {
            'user_id': 123,
            'query': 'def test(): pass',
            'response': 'хороший код',
            'rating': 'good',
            'feedback_text': 'Отлично!',
            'metadata': {'test': True}
        }
        await logger.log_feedback(**test_data)
        log_file = tmp_path / 'feedback.jsonl'
        assert log_file.exists()

        with open(log_file, 'r', encoding='utf-8') as f:
            lines = f.readlines()
            assert len(lines) == 1
            entry = json.loads(lines[0])

            assert entry['user_id'] == 123
            assert entry['rating'] == 'good'
            assert 'timestamp' in entry
            assert entry['metadata']['test'] is True

    @pytest.mark.asyncio
    async def test_log_feedback_handles_special_characters(self, tmp_path):
        logger = FeedbackLogger(str(tmp_path))

        await logger.log_feedback(
            user_id=123, 
            query='Код с "кавычками" и \n переносами',
            response='Ответ с "unicode" символами: é, ñ, 🚀',
            rating='bad',
            feedback_text='Текст 😊',
             metadata={"emoji": "🚀"}
        )

        log_file = tmp_path / 'feedback.jsonl'
        with open(log_file, 'r', encoding='utf-8') as f:
            entry = json.loads(f.readline())

            assert '"кавычками"'in entry['query_preview']

    @pytest.mark.asyncio
    async def test_log_feedback_with_empty_values(self, tmp_path):
        logger = FeedbackLogger(str(tmp_path))

        await logger.log_feedback(
            user_id=123,
            query='',
            response='',
            rating='auto_quick_action',
            feedback_text='',
            metadata={}
        )

        log_file = tmp_path / 'feedback.jsonl'
        with open(log_file, 'r', encoding='utf-8') as f:
            entry = json.loads(f.readline())
            assert entry['query_preview'] == ''
            assert entry['context']['has_code'] is False

    
