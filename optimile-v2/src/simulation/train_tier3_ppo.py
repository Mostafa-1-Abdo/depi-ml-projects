"""Train a V2 pointer PPO policy on synthetic train-route matrices only.

Behavior cloning from a deterministic classical teacher is followed by clipped
PPO updates with negative driving-time reward. No real driver data or ground
truth Egypt performance is claimed. Window feasibility is a separate solver.
"""
from __future__ import annotations
import argparse,json,math,random,time
from pathlib import Path
import numpy as np
import torch
from torch.nn import functional as F
from src.routing.ppo import PointerActorCritic,make_batch,rollout,evaluate_policy_top_m
from src.routing.algorithms import nearest_neighbor
from src.routing.local_search import improve_2opt_oropt_open_asym
from .features import read_cases


def trajectory_logprobs(net,b,actions):
    B,T=actions.shape;n=b['valid'].shape[1];device=actions.device
    visited=~b['valid'].clone();visited[:,0]=True
    masks=[];currents=[];cur=torch.zeros(B,dtype=torch.long,device=device);ar=torch.arange(B,device=device)
    active=torch.arange(T,device=device)[None]<(b['nv']-1)[:,None]
    for t in range(T):
        masks.append((~visited).clone());currents.append(cur.clone());a=actions[:,t]
        visited[ar,a]=visited[ar,a]|active[:,t];cur=torch.where(active[:,t],a,cur)
    cur=torch.stack(currents,dim=1);unv=torch.stack(masks,dim=1)
    rem=(b['nv'][:,None]-1-torch.arange(T,device=device)[None,:]).clamp(min=0)
    h,g,gk,gv,pk=net.encode(b);logits,value=net.pointer(h,g,gk,gv,pk,b,cur,unv,rem)
    dist=torch.distributions.Categorical(logits=logits)
    return dist.log_prob(actions),value,dist.entropy(),active


def teacher_actions(routes,b):
    n=int(b['valid'].shape[1]);A=torch.zeros((len(routes),n-1),dtype=torch.long,device=b['X'].device)
    for ix,r in enumerate(routes):
        mat=r['M'];order,_=improve_2opt_oropt_open_asym(nearest_neighbor(mat),mat,max_passes=10,use_oropt=True)
        A[ix,:len(order)-1]=torch.tensor(order[1:],device=A.device)
    return A


def discounted_returns(rewards,active,gamma=.99):
    out=torch.zeros_like(rewards);value=torch.zeros_like(rewards[:,0])
    for t in reversed(range(rewards.shape[1])):
        value=(rewards[:,t]+gamma*value)*active[:,t].float();out[:,t]=value
    return out


def run(dataset,out_dir,*,seed=42,bc_epochs=3,ppo_epochs=8,batch_size=8):
    if min(bc_epochs,ppo_epochs,batch_size)<1:raise ValueError('Epochs and batch size must be positive.')
    random.seed(seed);np.random.seed(seed);torch.manual_seed(seed);torch.set_num_threads(4)
    device=torch.device('cpu');root=Path(out_dir);root.mkdir(parents=True,exist_ok=False)
    meta,cases=read_cases(dataset);rts={s:[] for s in ('train','val','test')}
    for manifest,_,target in cases:rts[manifest.split].append(manifest.policy_input(target))
    tau=float(np.median(np.concatenate([r['M'][r['M']>0] for r in rts['train']])));tau=max(tau,1.)
    cfg={'fdim':12,'pdim':12,'d_model':64,'n_layers':2,'heads':4,'dropout':0.0,'tau':tau,'top_k_neighbors':8,'final_k':8,'top_m_polish':3,
         'local_search_max_passes':10,'use_oropt':True,'ppo_policy_file':'tier3_ppo_policy.pt','best_strategy':'V2 synthetic-trained PPO Best-of-8 + 2-opt/Or-opt',
         'source_kind':'simulation','seed':seed,'dataset_routes':meta['route_count'],'training_routes':len(rts['train'])}
    net=PointerActorCritic(fdim=12,pdim=12,d=64,nlayers=2,heads=4,dropout=0.).to(device)
    opt=torch.optim.Adam(net.parameters(),lr=3e-4);history=[];rng=np.random.default_rng(seed)
    def batches():
        order=rng.permutation(len(rts['train']))
        return [[rts['train'][i] for i in order[j:j+batch_size]] for j in range(0,len(order),batch_size)]
    def validation_cost():
        with torch.inference_mode():
            _,costs,_=evaluate_policy_top_m(net,rts['val'],tau=tau,top_k_neighbors=8,k=1,top_m=1,chunk=batch_size,seed=seed)
        return float(costs.mean())
    for epoch in range(1,bc_epochs+1):
        net.train();losses=[]
        for routes in batches():
            b=make_batch(routes,device,tau=tau,top_k_neighbors=8);a=teacher_actions(routes,b)
            logp,_,_,mask=trajectory_logprobs(net,b,a);loss=-logp[mask].mean();opt.zero_grad();loss.backward();torch.nn.utils.clip_grad_norm_(net.parameters(),1.0);opt.step();losses.append(float(loss.detach()))
        val=validation_cost();row={'phase':'bc','epoch':epoch,'loss':float(np.mean(losses)),'val_greedy_mean_drive_seconds':val};history.append(row);print(row,flush=True)
    torch.save({'state':net.state_dict(),'source_kind':'simulation'},root/'tier3_bc_policy.pt')
    # PPO on sampled trajectories, with frozen old probabilities, normalized
    # advantages, clipped ratio and a value-function loss.
    opt=torch.optim.Adam(net.parameters(),lr=1e-4);best=float('inf')
    for epoch in range(1,ppo_epochs+1):
        losses=[];net.train()
        for routes in batches():
            b=make_batch(routes,device,tau=tau,top_k_neighbors=8)
            with torch.no_grad():
                buf=rollout(net,b,mode='sample');a=buf['A'];old_log,old_value,_,mask=trajectory_logprobs(net,b,a)
                returns=discounted_returns(buf['R'],mask);adv=returns-old_value;scale=adv[mask].std(unbiased=False).clamp(min=1e-6);adv=(adv-adv[mask].mean())/scale
            for _ in range(2):
                logp,value,entropy,mask=trajectory_logprobs(net,b,a);ratio=torch.exp((logp-old_log).clamp(-20,20));objective=torch.minimum(ratio*adv,ratio.clamp(.8,1.2)*adv)
                loss=-objective[mask].mean()+.25*F.smooth_l1_loss(value[mask],returns[mask])-.01*entropy[mask].mean()
                if not torch.isfinite(loss):raise RuntimeError('Nonfinite PPO loss.')
                opt.zero_grad();loss.backward();torch.nn.utils.clip_grad_norm_(net.parameters(),1.0);opt.step();losses.append(float(loss.detach()))
        val=validation_cost();row={'phase':'ppo','epoch':epoch,'loss':float(np.mean(losses)),'val_greedy_mean_drive_seconds':val};history.append(row);print(row,flush=True)
        if val<best:
            best=val;torch.save({'state':net.state_dict(),'source_kind':'simulation','epoch':epoch},root/'tier3_ppo_policy.pt')
    (root/'tier3_config.json').write_text(json.dumps(cfg,indent=2)+'\n')
    (root/'ppo_training_history.json').write_text(json.dumps({'source_kind':'simulation','checkpoint_selected_by':'validation greedy mean driving time','history':history},indent=2)+'\n')
    print('Selected PPO validation cost',best,flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dataset',required=True);p.add_argument('--out-dir',required=True);p.add_argument('--seed',type=int,default=42);p.add_argument('--bc-epochs',type=int,default=3);p.add_argument('--ppo-epochs',type=int,default=8);p.add_argument('--batch-size',type=int,default=8);a=p.parse_args();run(a.dataset,a.out_dir,seed=a.seed,bc_epochs=a.bc_epochs,ppo_epochs=a.ppo_epochs,batch_size=a.batch_size)
