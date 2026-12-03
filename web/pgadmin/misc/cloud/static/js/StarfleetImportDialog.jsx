/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { useEffect, useMemo, useRef, useState } from 'react';
import PropTypes from 'prop-types';
import { Box } from '@mui/material';
import pgAdmin from 'sources/pgadmin';
import gettext from 'sources/gettext';
import url_for from 'sources/url_for';
import getApiInstance from '../../../../static/js/api_instance';
import { ModalContent, ModalFooter } from '../../../../static/js/components/ModalContent';
import { DefaultButton, PrimaryButton } from '../../../../static/js/components/Buttons';
import { FormFooterMessage, InputCheckbox, InputSelect, MESSAGE_TYPE } from '../../../../static/js/components/FormComponents';
import { StarfleetCredentials, validateStarfleetStep1, verifyStarfleetCredentials } from './starfleet';
import { CloudWizardEventsContext } from './CloudWizard';

const STEP = {SIGN_IN: 'signin', SELECT: 'select', RESULTS: 'results'};
// The import endpoint's MAX_IMPORT_ITEMS.
const MAX_IMPORT_ITEMS = 200;
const rowKey = (item)=>`${item.db_id}/${item.branch_id ?? ''}`;
const pair = (item)=>({db_id: item.db_id, branch_id: item.branch_id ?? null});

function errorText(err) {
  return err?.response?.data?.errormsg || gettext('Unable to reach pgEdge Starfleet.');
}

function roleOptions() {
  return [
    {label: gettext('Admin'), value: 'admin'},
    {label: gettext('Application'), value: 'app'},
    {label: gettext('Application (read only)'), value: 'read_only'},
  ];
}

export function StarfleetImportContent({gid, groupItem, onClose}) {
  const [step, setStep] = useState(STEP.SIGN_IN);
  const [signInKey, setSignInKey] = useState(0);
  const [cred, setCred] = useState({});
  const [allowSave, setAllowSave] = useState(false);
  const [inventory, setInventory] = useState({client_ip: '', items: []});
  const [selected, setSelected] = useState({});
  const [role, setRole] = useState('admin');
  const [savePassword, setSavePassword] = useState(false);
  const [addMyIp, setAddMyIp] = useState(false);
  const [results, setResults] = useState([]);
  const [signInAgain, setSignInAgain] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const loading = useRef(false);

  useEffect(()=>{
    getApiInstance().get(url_for('starfleet.signin_options'))
      .then((res)=>setAllowSave(Boolean(res.data?.data?.allow_save_password)))
      .catch(()=>setAllowSave(false));
    // Sign out on close, as the deployment wizard does, so a refresh
    // token is not left in the session.
    return ()=>{
      getApiInstance().post(url_for('starfleet.clear_session'))
        .catch((err)=>console.warn(err));
    };
  }, []);

  // The credentials form reports sign-in progress and errors through the
  // wizard's event bus; show them in this dialog instead.
  const events = useMemo(()=>({
    fireEvent: (_event, msg)=>setMessage(msg?.[1] ? msg : null),
  }), []);

  const backToSignIn = (msg)=>{
    setSignInKey((k)=>k + 1);
    setCred({});
    setSignInAgain(false);
    setStep(STEP.SIGN_IN);
    setMessage(msg ? [MESSAGE_TYPE.ERROR, msg] : null);
  };

  const loadInventory = ()=>{
    if (loading.current) return;
    loading.current = true;
    setBusy(true);
    setMessage(null);
    return getApiInstance().get(url_for('starfleet.inventory'))
      .then((res)=>{
        const data = res.data.data;
        setInventory(data);
        setSelected(Object.fromEntries(
          data.items.filter((i)=>i.reachable && i.status == 'available').map((i)=>[rowKey(i), true])));
        setStep(STEP.SELECT);
      })
      .catch((err)=>{
        if (err?.response?.status == 401) {
          backToSignIn(errorText(err));
        } else {
          setStep(STEP.SELECT);
          setInventory({client_ip: '', items: []});
          setMessage([MESSAGE_TYPE.ERROR, errorText(err)]);
        }
      })
      .finally(()=>{
        loading.current = false;
        setBusy(false);
      });
  };

  // Confirms the chosen tenant, or checks the API client credentials,
  // the same way the deployment wizard's Next button does.
  const continueSignIn = ()=>{
    setBusy(true);
    setMessage([MESSAGE_TYPE.INFO, gettext('Validating credentials...')]);
    verifyStarfleetCredentials(cred)
      .then(()=>loadInventory())
      .catch((err)=>setMessage([MESSAGE_TYPE.ERROR, errorText(err)]))
      .finally(()=>setBusy(false));
  };

  const chosen = inventory.items.filter((i)=>selected[rowKey(i)]);
  const tooMany = chosen.length > MAX_IMPORT_ITEMS;
  const canAllowlist = chosen.some((i)=>i.can_allowlist);
  const addIp = canAllowlist && addMyIp;

  const refreshGroup = ()=>{
    pgAdmin.Browser.tree.refresh(groupItem).catch((err)=>console.warn(err));
  };

  const runImport = ()=>{
    setBusy(true);
    setMessage(null);
    getApiInstance().post(url_for('starfleet.import_servers'), {
      gid, role, items: chosen.map(pair),
      save_password: allowSave && savePassword, add_my_ip: addIp,
    }).then((res)=>{
      setResults(res.data.data.results);
      setStep(STEP.RESULTS);
    }).catch((err)=>{
      const partial = err?.response?.data?.data?.results;
      if (err?.response?.status == 401 && partial?.length) {
        // Keep what was saved in view; signing in again is offered below.
        setResults(partial);
        setSignInAgain(true);
        setStep(STEP.RESULTS);
        setMessage([MESSAGE_TYPE.ERROR, errorText(err)]);
      } else if (err?.response?.status == 401) {
        backToSignIn(errorText(err));
      } else {
        setMessage([MESSAGE_TYPE.ERROR, errorText(err)]);
      }
    }).finally(()=>{
      // Items before a failure may already be saved.
      refreshGroup();
      setBusy(false);
    });
  };

  const outcomeText = {
    added: gettext('Added'), updated: gettext('Updated'), error: gettext('Failed'),
  };

  return (
    <ModalContent>
      <Box sx={{padding: '1rem', flexGrow: 1, overflow: 'auto'}}>
        {step == STEP.SIGN_IN && <>
          <CloudWizardEventsContext.Provider value={events}>
            <StarfleetCredentials key={signInKey} cloudProvider='starfleet'
              setStarfleetCredData={setCred} />
          </CloudWizardEventsContext.Provider>
        </>}
        {step == STEP.SELECT && <>
          {inventory.items.length == 0 && !message &&
            <Box>{gettext('No pgEdge Starfleet databases were found for this tenant.')}</Box>}
          {inventory.items.map((item)=>{
            const key = rowKey(item);
            return (
              <Box key={key} sx={{marginBottom: '0.5rem'}}>
                <InputCheckbox cid={`sf-${key}`} value={Boolean(selected[key])}
                  controlProps={{label: `${item.label} (${item.status}) ${item.host}:${item.port}`}}
                  onChange={(e)=>setSelected({...selected, [key]: e.target.checked})} />
                {!item.reachable && item.branch_id == null &&
                  <Box component="span" sx={{marginLeft: '0.5rem', fontStyle: 'italic'}}>{gettext('not reachable')}</Box>}
                {!item.reachable && item.branch_id != null &&
                  <Box sx={{marginLeft: '2rem'}}>
                    {gettext('Not reachable from this address. Recreate the branch with this address allowed.')}
                  </Box>}
              </Box>
            );
          })}
          <Box sx={{margin: '0.75rem 0'}}>
            <Box component="label" htmlFor="sf-role">{gettext('Connect as')}</Box>
            <InputSelect inputId="sf-role" value={role} onChange={setRole} options={roleOptions()}
              controlProps={{allowClear: false}} />
          </Box>
          <InputCheckbox cid="sf-save-password" value={allowSave && savePassword}
            disabled={!allowSave} onChange={(e)=>setSavePassword(e.target.checked)}
            controlProps={{label: gettext('Save password')}} />
          <InputCheckbox cid="sf-add-ip" value={addIp} disabled={!canAllowlist}
            onChange={(e)=>setAddMyIp(e.target.checked)}
            controlProps={{label: gettext('Add my IP address (%s) to the selected databases\' allowlists', inventory.client_ip)}} />
          {tooMany &&
            <Box sx={{marginTop: '0.5rem'}}>
              {gettext('Select at most %s databases or branches to import at once.', MAX_IMPORT_ITEMS)}
            </Box>}
        </>}
        {step == STEP.RESULTS && results.map((r)=>(
          <Box key={rowKey(r)} sx={{marginBottom: '0.5rem'}}>
            <Box sx={{fontWeight: 'bold'}}>{r.label}: {outcomeText[r.outcome] || r.outcome}</Box>
            {(r.messages || []).map((m, i)=><Box key={i}>{m}</Box>)}
          </Box>
        ))}
        {message && <FormFooterMessage type={message[0]} message={message[1]}
          onClose={()=>setMessage(null)} plainText />}
      </Box>
      <ModalFooter>
        {step == STEP.RESULTS && signInAgain &&
          <PrimaryButton onClick={()=>backToSignIn()}>
            {gettext('Sign in again')}
          </PrimaryButton>}
        {step == STEP.SIGN_IN &&
          <PrimaryButton onClick={continueSignIn} disabled={busy || validateStarfleetStep1(cred)}>
            {gettext('Next')}
          </PrimaryButton>}
        {step == STEP.SELECT &&
          <PrimaryButton onClick={runImport} disabled={busy || chosen.length == 0 || tooMany}>
            {gettext('Import')}
          </PrimaryButton>}
        <DefaultButton onClick={onClose}>
          {step == STEP.RESULTS ? gettext('Close') : gettext('Cancel')}
        </DefaultButton>
      </ModalFooter>
    </ModalContent>
  );
}

StarfleetImportContent.propTypes = {
  gid: PropTypes.number.isRequired,
  groupItem: PropTypes.any,
  onClose: PropTypes.func,
};

export function showStarfleetImport(gid, groupItem) {
  pgAdmin.Browser.notifier.showModal(
    gettext('Import from pgEdge Starfleet'),
    (onClose)=><StarfleetImportContent gid={gid} groupItem={groupItem} onClose={onClose} />,
    {
      isFullScreen: false,
      isResizeable: true,
      showFullScreen: false,
      isFullWidth: false,
      dialogWidth: 700,
      dialogHeight: 600,
      id: 'id-starfleet-import',
    }
  );
}
