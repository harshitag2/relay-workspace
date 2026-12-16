import copy

import pytest
from fastapi.testclient import TestClient

from relay.app import create_app
from relay.contact_formats import email_address, phone_number
from relay.engine import validate_grounding
from relay.voice_intake import process_conversation
from relay.voice_store import VoiceStore
from relay.voice_gateway import create_gateway


def conversation(contact="harshit at example dot com"):
    return [{"role":"assistant","text":"May I have your full name?"},
            {"role":"user","text":"Harshit Agarwal"},
            {"role":"assistant","text":"What email address or phone number should our team use?"},
            {"role":"user","text":contact},
            {"role":"assistant","text":"Your email is harshit@example.com. Is that correct?" if 'example' in contact else "Your phone number is 9876543210. Is that correct?"},
            {"role":"user","text":"Yes."},
            {"role":"assistant","text":"What would you like to build?"},
            {"role":"user","text":"I need a website. Budget is 30,000 INR, ready in 4 weeks."}]


@pytest.mark.parametrize("spoken,expected",[("harshit at example dot com","harshit@example.com"),
    ("My email is harsh dot test at example dot org.","harsh.test@example.org"),
    ("a underscore b at example dot co dot uk","a_b@example.co.uk"),
    ("No, it's jane dash doe at example dot com","jane-doe@example.com"),
    ("at@example.com","at@example.com")])
def test_explicit_spoken_email_formatting(spoken,expected):
    assert email_address(spoken)==expected


@pytest.mark.parametrize("spoken",["harshit at gmail", "use my usual email", "jane at example", "No thanks", "jane@example..com"])
def test_email_does_not_guess_missing_or_invalid_domain(spoken):
    assert email_address(spoken) is None


@pytest.mark.parametrize('text',[
    'Email ananya@example.com. Please have a human review the scope with me.',
    'ananya@example.com. Thanks',
    'ananya@example.com please call me',
    'ananya at example dot com please call me',
    'ananya at example dot com. Thanks',
])
def test_email_formatter_does_not_join_following_prose_into_the_domain(text):
    assert email_address(text) is None


def test_literal_contact_with_following_sentence_remains_grounded_and_confirmable():
    messages=conversation('Email harshit@example.com. Please have a human review the scope with me.')
    result=process_conversation(messages)
    assert result['facts']['email']=={'value':'harshit@example.com','evidence':'harshit@example.com'}
    assert result['voice_intake']['contact_confirmed'] and result['voice_intake']['complete']


def test_explicit_spaced_address_symbols_still_work():
    assert email_address('jane . doe @ example . com')=='jane.doe@example.com'


@pytest.mark.parametrize("spoken,expected",[("9 8 7 6 5 4 3 2 1 0","9876543210"),
    ("nine eight seven six five four three two one zero","9876543210"),
    ("My phone number is plus nine one nine eight seven six five four three two one zero","+919876543210"),
    ("+44 20 7946 0958","+442079460958")])
def test_spoken_phone_keeps_only_explicit_digits_and_country_code(spoken,expected):
    assert phone_number(spoken)==expected


@pytest.mark.parametrize("spoken",["1234", "six seven eight", "call me later", "I cannot share my number", "+000000000"])
def test_incomplete_phone_is_not_invented(spoken):
    assert phone_number(spoken) is None


def test_bare_name_and_spoken_email_form_a_complete_grounded_brief():
    messages=conversation()
    result=process_conversation(messages)
    assert result["facts"]["name"]=={"value":"Harshit Agarwal","evidence":"Harshit Agarwal"}
    assert result["facts"]["email"]=={"value":"harshit@example.com","evidence":"harshit at example dot com"}
    assert result["voice_intake"]["complete"] and result["qualification"]["missing"]==[]
    assert result["qualification"]["score"]==100
    assert "budget range" not in result["draft"] and "email or phone" not in result["draft"]
    validate_grounding(result["facts"],"\n".join(m["text"] for m in messages if m["role"]=="user"))


def test_phone_alone_is_enough_contact():
    result=process_conversation(conversation("nine eight seven six five four three two one zero"))
    assert result["facts"]["phone"]["value"]=="9876543210"
    assert result["facts"]["email"] is None and result["voice_intake"]["complete"]


def test_name_is_not_inferred_without_a_name_question():
    result=process_conversation([{"role":"user","text":"Harshit Agarwal"}])
    assert result["facts"]["name"] is None and "name" in result["voice_intake"]["missing"]


def test_agent_readback_and_yes_cannot_supply_contact_facts():
    result=process_conversation([{"role":"assistant","text":"Your name is Jane Doe, email jane@example.com, phone +919876543210, correct?"},
                                 {"role":"user","text":"Yes."}])
    assert all(result["facts"][field] is None for field in ("name","email","phone"))
    assert not result["voice_intake"]["complete"]


@pytest.mark.parametrize("reply",["No thanks","I prefer not to share","Yes","I'm fine"])
def test_name_refusals_and_acknowledgements_remain_missing(reply):
    result=process_conversation([{"role":"assistant","text":"What is your full name?"},{"role":"user","text":reply}])
    assert result["facts"]["name"] is None


def test_latest_customer_correction_replaces_earlier_email():
    messages=conversation()
    messages[4:4]=[{"role":"assistant","text":"Is that email correct?"},{"role":"user","text":"No, it's harsh dot corrected at example dot org"}]
    result=process_conversation(messages)
    assert result["facts"]["email"]["value"]=="harsh.corrected@example.org"
    assert result["facts"]["email"]["evidence"]==messages[5]["text"]


def test_normalization_cannot_invent_a_different_email():
    messages=conversation();result=process_conversation(messages)
    facts=copy.deepcopy(result["facts"]);facts["email"]["value"]="invented@example.com"
    with pytest.raises(ValueError):validate_grounding(facts,"\n".join(m["text"] for m in messages if m["role"]=="user"))


def test_complete_conversation_saves_name_contact_budget_and_original_quotes(tmp_path):
    with TestClient(create_app(tmp_path/"contacts.db")) as client:
        ledger=VoiceStore(client.app.state.store)
        messages=conversation()
        call_id,_=ledger.ingest({"type":"end-of-call-report","call":{"id":"contact-browser-call","type":"webCall"},
            "artifact":{"messages":[{"role":m["role"],"message":m["text"]} for m in messages]}})
        preview=client.get(f"/api/voice/calls/{call_id}").json()
        assert preview["extraction"]["voice_intake"]["complete"]
        saved=client.post(f"/api/voice/calls/{call_id}/intake").json()
        lead=client.get('/api/leads/'+saved["lead_id"]).json()
        assert lead["facts"]["name"]["value"]=="Harshit Agarwal"
        assert lead["facts"]["email"]["value"]=="harshit@example.com"
        assert lead["qualification"]["budget_inr"]==30000 and lead["qualification"]["score"]==100
        assert lead["voice_intake"]["complete"] and lead["source"]=="Browser voice"
        assert "harshit at example dot com" in lead["raw"] and "May I have" not in lead["raw"]
        assert lead["status"]=="New" and not lead["approved_at"]


def test_contact_requires_matching_readback_and_customer_confirmation():
    messages=conversation()
    messages[4]["text"]="Your email is wrong@example.com. Is that correct?"
    result=process_conversation(messages)
    assert result["facts"]["email"]["value"]=="harshit@example.com"
    assert not result["voice_intake"]["contact_confirmed"]
    assert "contact confirmation" in result["voice_intake"]["missing"]


def test_hangup_before_readback_confirmation_remains_incomplete():
    result=process_conversation(conversation()[:4])
    assert result["voice_intake"]["has_name"] and result["voice_intake"]["has_contact"]
    assert not result["voice_intake"]["complete"]


def test_international_phone_can_be_confirmed_without_invented_country_code():
    messages=conversation("My phone number is +44 20 7946 0958")
    messages[4]["text"]="Your phone number is +44 20 7946 0958. Is that correct?"
    result=process_conversation(messages)
    assert result["facts"]["phone"]["value"]=="+442079460958"
    assert result["voice_intake"]["complete"]


@pytest.mark.parametrize("confirmed",[True,False])
def test_gateway_auto_saves_only_a_complete_confirmed_enquiry(tmp_path,monkeypatch,confirmed):
    path=tmp_path/"gateway-contact.db";secret="local-test-secret-"+"x"*40
    monkeypatch.setenv("VAPI_WEBHOOK_SECRET",secret);monkeypatch.setenv("VAPI_ASSISTANT_ID","assistant-test")
    messages=conversation()
    if not confirmed:messages[5]["text"]="Please continue."
    payload={"message":{"type":"end-of-call-report","call":{"id":"complete-contact-call","assistantId":"assistant-test","type":"webCall"},
        "artifact":{"messages":[{"role":m["role"],"message":m["text"]} for m in messages]}}}
    with TestClient(create_app(path)) as client,TestClient(create_gateway(path)) as gateway:
        response=gateway.post('/vapi/webhook',json=payload,headers={"Authorization":"Bearer "+secret})
        assert response.status_code==200
        leads=client.get('/api/leads').json()
        assert len(leads)==(1 if confirmed else 0)
        call=client.get('/api/voice').json()['calls'][0]
        if confirmed:
            lead=client.get('/api/leads/'+leads[0]['id']).json()
            assert call['lead_id']==lead['id'] and lead['source']=='Browser voice'
            assert lead['voice_intake']['complete'] and lead['voice_intake']['contact_confirmed']
            assert lead['status']=='New' and not lead['approved_at']
            assert lead['facts']['name']['value']=='Harshit Agarwal'
            assert lead['facts']['email']['value']=='harshit@example.com'
            assert lead['qualification']['budget_inr']==30000
            before=lead['version']
            assert gateway.post('/vapi/webhook',json=payload,headers={"Authorization":"Bearer "+secret}).json()['duplicate']
            assert len(client.get('/api/leads').json())==1
            saved=client.get('/api/leads/'+lead['id']).json()
            assert saved['version']==before and len([e for e in saved['events'] if e['kind']=='phone_call_reviewed'])==1
        else:
            assert call['lead_id'] is None


def test_contact_confirmation_cannot_be_borrowed_from_later_user_data():
    messages=[{"role":"assistant","text":"Is your email harshit@example.com correct?"},{"role":"user","text":"Yes."}]+conversation()[:4]
    result=process_conversation(messages)
    assert result['facts']['email']['value']=='harshit@example.com'
    assert not result['voice_intake']['contact_confirmed']


def test_spoken_correction_after_combined_recap_is_still_grounded():
    messages=conversation()
    messages[4:6]=[{"role":"assistant","text":"Your name is Harshit Agarwal and email harshit@example.com. Is that correct?"},
        {"role":"user","text":"No, it's harsh at example dot org"},
        {"role":"assistant","text":"Your email is harsh@example.org. Is that correct?"},
        {"role":"user","text":"Yes, that's correct."}]
    result=process_conversation(messages)
    assert result['facts']['email']['value']=='harsh@example.org' and result['voice_intake']['complete']


def test_rejected_final_contact_readback_cancels_earlier_confirmation():
    messages=conversation()+[{"role":"assistant","text":"Your email is harshit@example.com. Is that correct?"},
                             {"role":"user","text":"No, that is not correct."}]
    result=process_conversation(messages)
    assert not result['voice_intake']['contact_confirmed'] and not result['voice_intake']['complete']
