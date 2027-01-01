---
title: Policy Optimization from REINFORCE to GRPO
date: 2027-01-01T16:11:00+08:00
tags: [Reinforcement-Learning]
summary: How do we decide which actions deserve credit and how far to update a policy? A step-by-step derivation of REINFORCE, TRPO, PPO, and GRPO.
---

> **TL;DR** — REINFORCE weights sampled actions by their returns. TRPO constrains how much the policy can change. PPO uses clipping to discourage large updates. GRPO estimates advantages by comparing rewards across answers to the same prompt, eliminating the need for a separate critic.

## Policy Gradients

### Deriving the Simplest Policy Gradient

*This derivation follows OpenAI’s [Intro to Policy Optimization](https://spinningup.openai.com/en/latest/spinningup/rl_intro3.html).*

Here, we consider the case of a stochastic, parameterized policy, \(\pi_\theta\). We aim to maximize the expected return \(J(\pi_\theta)=\mathbb E_{\tau\sim\pi_\theta}[R(\tau)]\). We would like to optimize the policy by gradient ascent, for example

$$
\theta_{k+1}=\theta_k+\alpha\left.\nabla_\theta J(\pi_\theta)\right|_{\theta=\theta_k}.
$$

The gradient of policy performance, \(\nabla_\theta J(\pi_\theta)\), is called the **policy gradient**, and algorithms that optimize the policy this way are called **policy gradient algorithms.** (Examples include REINFORCE and TRPO. PPO is often referred to as a policy gradient algorithm, though this is slightly inaccurate.)

To actually use this algorithm, we need an expression for the policy gradient which we can numerically compute. This involves two steps:
- Deriving the analytical gradient of policy performance, which turns out to have the form of an expected value
- Forming a sample estimate of that expected value, which can be computed with data from a finite number of agent-environment interaction steps.

In this subsection, we’ll find the simplest form of that expression. In later subsections, we’ll show how to improve on the simplest form to get the version we actually use in standard policy gradient implementations.

We’ll begin by laying out a few facts which are useful for deriving the analytical gradient.

**1. Probability of a Trajectory.** The probability of a trajectory \(\tau=(s_0,a_0,\ldots,s_T,a_T,s_{T+1})\) given that actions come from \(\pi_\theta\) is

$$
P(\tau\mid\theta)=\rho_0(s_0)\prod_{t=0}^T P(s_{t+1}\mid s_t,a_t)\pi_\theta(a_t\mid s_t).
$$

**2. The Log-Derivative Trick.** The log-derivative trick is based on a simple rule from calculus: \(\mathrm d\log x/\mathrm dx=1/x\). When rearranged and combined with chain rule, we get:

$$
\nabla_\theta P(\tau\mid\theta)=P(\tau\mid\theta)\nabla_\theta\log P(\tau\mid\theta).
$$

**3. Log-Probability of a Trajectory.** The log-prob of a trajectory is just

$$
\log P(\tau\mid\theta)=\log\rho_0(s_0)+\sum_{t=0}^T
\left(\log P(s_{t+1}\mid s_t,a_t)+\log\pi_\theta(a_t\mid s_t)\right).
$$

**4. Grad-Log-Prob of a Trajectory.** The environment has no dependence on \(\theta\), so gradients of \(\rho_0(s_0)\), \(P(s_{t+1}\mid s_t,a_t)\), and \(R(\tau)\) are zero. The gradient of the log-prob of a trajectory is thus

$$
\nabla_\theta\log P(\tau\mid\theta)=\sum_{t=0}^T\nabla_\theta\log\pi_\theta(a_t\mid s_t).
$$

Putting it all together, we derive the following:

$$
\begin{aligned}
\nabla_\theta J(\pi_\theta)
&=\nabla_\theta\mathbb E_{\tau\sim\pi_\theta}[R(\tau)]\\
&=\nabla_\theta\int_\tau P(\tau\mid\theta)R(\tau)\,\mathrm d\tau\\
&=\int_\tau\nabla_\theta P(\tau\mid\theta)R(\tau)\,\mathrm d\tau\\
&=\int_\tau P(\tau\mid\theta)\nabla_\theta\log P(\tau\mid\theta)R(\tau)\,\mathrm d\tau\\
&=\mathbb E_{\tau\sim\pi_\theta}[\nabla_\theta\log P(\tau\mid\theta)R(\tau)]\\
&=\mathbb E_{\tau\sim\pi_\theta}\left[\sum_{t=0}^T\nabla_\theta\log\pi_\theta(a_t\mid s_t)R(\tau)\right].
\end{aligned}
$$

This is an expectation, which means that we can estimate it with a sample mean. If we collect a set of trajectories \(\mathcal D=\{\tau_i\}_{i=1}^N\) where each trajectory is obtained by letting the agent act in the environment using the policy \(\pi_\theta\), the policy gradient can be estimated with

$$
\hat g=\frac{1}{|\mathcal D|}\sum_{\tau\in\mathcal D}\sum_{t=0}^T
\nabla_\theta\log\pi_\theta(a_t\mid s_t)R(\tau).
$$

where \(|\mathcal D|\) is the number of trajectories in \(\mathcal D\) (here, \(N\)).

This last expression is the simplest version of the computable expression we desired. Assuming that we have represented our policy in a way which allows us to calculate \(\nabla_\theta\log\pi_\theta(a\mid s)\), and if we are able to run the policy in the environment to collect the trajectory dataset, we can compute the policy gradient and take an update step.

### REINFORCE

If we use the estimate we just derived to take a step of gradient ascent, collect a new set of trajectories, and repeat, we get the simplest version of **REINFORCE**.

In this version, we multiply the grad-log-prob of every action in a trajectory by the same number, \(R(\tau)\). How much of the return should we attribute to the action taken at time \(t\)? To answer this question, it’ll be useful to write the policy gradient in the more general form

$$
\nabla_\theta J(\pi_\theta)=\mathbb E_{\tau\sim\pi_\theta}
\left[\sum_{t=0}^T\nabla_\theta\log\pi_\theta(a_t\mid s_t)\Phi_t\right].
$$

We already know that \(\Phi_t=R(\tau)\) works. We’ll now find a few other choices of \(\Phi_t\) which give us the same policy gradient, but can give us quite different variances when we estimate it with a sample mean.

**1. Reward-to-Go.** By the time we sample \(a_t\), we’ve already received all of the rewards up to time \(t-1\). To see what happens to these rewards in the policy gradient, recall the log-derivative trick. At any fixed state \(s\),

$$
\begin{aligned}
\mathbb E_{a\sim\pi_\theta(\cdot\mid s)}
\left[\nabla_\theta\log\pi_\theta(a\mid s)\right]
&=\int_a\nabla_\theta\pi_\theta(a\mid s)\,\mathrm da\\
&=\nabla_\theta 1=0.
\end{aligned}
$$

If we fix the history up to and including \(s_t\), all of the past rewards are constants, so we can pull them out of the expectation over \(a_t\). By the identity above, their contribution to the policy gradient is zero. This leaves us with the **reward-to-go**,

$$
\Phi_t=\hat R_t=\sum_{t'=t}^T R(s_{t'},a_{t'},s_{t'+1}).
$$

**2. Baselines.** By exactly the same argument, for any function \(b\) of the state,

$$
\mathbb E_{a_t\sim\pi_\theta(\cdot\mid s_t)}
\left[\nabla_\theta\log\pi_\theta(a_t\mid s_t)b(s_t)\right]=0.
$$

So we’re free to use \(\Phi_t=\hat R_t-b(s_t)\). We call \(b\) a **baseline**. A particularly useful choice is the on-policy value function \(V^{\pi_\theta}(s_t)\). With this choice, the weight on the grad-log-prob tells us how much better or worse we did than we expected to do from \(s_t\).

**3. The Advantage Function.** Once we’ve fixed \(s_t\) and \(a_t\), we know the grad-log-prob of \(a_t\). We can therefore take the conditional expectation of the remaining factor in the product,

$$
\begin{aligned}
\mathbb E_{\tau\sim\pi_\theta}
\left[\hat R_t-V^{\pi_\theta}(s_t)\mid s_t,a_t\right]
&=Q^{\pi_\theta}(s_t,a_t)-V^{\pi_\theta}(s_t)\\
&=A^{\pi_\theta}(s_t,a_t).
\end{aligned}
$$

Putting it all together, we get the **advantage** form of the policy gradient,

$$
\nabla_\theta J(\pi_\theta)=\mathbb E_{\tau\sim\pi_\theta}
\left[\sum_{t=0}^T\nabla_\theta\log\pi_\theta(a_t\mid s_t)
A^{\pi_\theta}(s_t,a_t)\right].
$$

To compute an update at \(\theta_k\), we collect a set of trajectories \(\mathcal D_k\) using \(\pi_{\theta_k}\) and form an estimate \(\hat A_t\) of \(A^{\pi_{\theta_k}}(s_t,a_t)\). Our estimate of the policy gradient is then

$$
\hat g_k=\frac{1}{|\mathcal D_k|}\sum_{\tau\in\mathcal D_k}\sum_{t=0}^T
\left.\nabla_\theta\log\pi_\theta(a_t\mid s_t)\right|_{\theta=\theta_k}\hat A_t.
$$

## Trust Region Methods

### TRPO

So far, we’ve been concerned with how to compute \(\hat g_k\). We still have to decide how far to go in the direction of \(\hat g_k\). In the update

$$
\theta_{k+1}=\theta_k+\alpha\hat g_k,
$$

the step size \(\alpha\) controls how far we move in parameter space. How much does this tell us about the change in the policy? Depending on where we are in parameter space, the same size step can produce very different changes in the action probabilities.

**Trust Region Policy Optimization (TRPO)** puts a constraint on the change in the policy itself. The update is given by the solution to the following optimization problem,

$$
\begin{aligned}
\theta_{k+1}&=\arg\max_\theta\mathcal L(\theta_k,\theta)\\
\text{s.t.}\quad&\bar D_{\mathrm{KL}}(\theta\mathbin\Vert\theta_k)\leq\delta.
\end{aligned}
$$

Here \(\mathcal L(\theta_k,\theta)\) is called the **surrogate advantage**,

$$
\mathcal L(\theta_k,\theta)=\mathbb E_{s,a\sim\pi_{\theta_k}}
\left[\frac{\pi_\theta(a\mid s)}{\pi_{\theta_k}(a\mid s)}
A^{\pi_{\theta_k}}(s,a)\right].
$$

The probability ratio lets us change the distribution over actions from \(\pi_{\theta_k}\) to \(\pi_\theta\) at each \(s\). The distribution over states, however, is still the one we get by running \(\pi_{\theta_k}\). If the two policies visit very different states, the surrogate can give us a poor estimate of how much we’ve improved.

To keep the policies close, we bound the average KL-divergence between their action distributions at states visited by \(\pi_{\theta_k}\),

$$
\bar D_{\mathrm{KL}}(\theta\mathbin\Vert\theta_k)
=\mathbb E_{s\sim\pi_{\theta_k}}\left[
D_{\mathrm{KL}}\left(\pi_\theta(\cdot\mid s)\mathbin\Vert
\pi_{\theta_k}(\cdot\mid s)\right)\right].
$$

How do we compute the update? We approximate \(\mathcal L\) to first order and \(\bar D_{\mathrm{KL}}\) to second order around \(\theta_k\). Calling the gradient of the objective \(g\) and the Hessian of the constraint \(H\), the solution to the approximate problem is

$$
\theta_{k+1}=\theta_k+\sqrt{\frac{2\delta}{g^\top H^{-1}g}}\,H^{-1}g.
$$

In practice, we use **conjugate gradient** to approximately solve \(Hx=g\). This gives us the direction \(H^{-1}g\) using only Hessian-vector products. Since the approximations we made are only good locally, we use a **backtracking line search** along this direction, shortening the step until it improves the sample estimate of the surrogate advantage and satisfies the KL constraint.

### PPO

Each iteration of conjugate gradient requires a Hessian-vector product, and each step of the line search requires another evaluation of the objective and constraint. Can we get some of the benefit of a trust region using only first-order optimization?

One way to do this is to ask when a particular state-action pair should stop contributing to the improvement of the objective. In the TRPO objective, if \(A^{\pi_{\theta_k}}(s,a)>0\), we can always improve the corresponding term by increasing \(\pi_\theta(a\mid s)\), however much we’ve already increased it. If \(A^{\pi_{\theta_k}}(s,a)<0\), the same is true of decreasing \(\pi_\theta(a\mid s)\).

**Proximal Policy Optimization (PPO)** addresses this in its clipped version, **PPO-Clip**, by putting a ceiling on how much we can gain from each of these changes. The policy update is

$$
\theta_{k+1}=\arg\max_\theta\mathbb E_{s,a\sim\pi_{\theta_k}}
\left[L(s,a,\theta_k,\theta)\right],
$$

where

$$
\begin{aligned}
L(s,a,\theta_k,\theta)=\min\Bigg(&
\frac{\pi_\theta(a\mid s)}{\pi_{\theta_k}(a\mid s)}A^{\pi_{\theta_k}}(s,a),\\
&\operatorname{clip}\left(\frac{\pi_\theta(a\mid s)}{\pi_{\theta_k}(a\mid s)},
1-\epsilon,1+\epsilon\right)A^{\pi_{\theta_k}}(s,a)\Bigg).
\end{aligned}
$$

To see what the min is doing here, it helps to rewrite \(L\) in the equivalent form

$$
L(s,a,\theta_k,\theta)=\min\left(
\frac{\pi_\theta(a\mid s)}{\pi_{\theta_k}(a\mid s)}A^{\pi_{\theta_k}}(s,a),
\,g\left(\epsilon,A^{\pi_{\theta_k}}(s,a)\right)\right),
$$

where

$$
g(\epsilon,A)=
\begin{cases}
(1+\epsilon)A & A\geq 0,\\
(1-\epsilon)A & A<0.
\end{cases}
$$

**1. Positive Advantage.** Once \(\pi_\theta(a\mid s)\) reaches \((1+\epsilon)\pi_{\theta_k}(a\mid s)\), increasing it any further leaves \(L\) unchanged.

**2. Negative Advantage.** Once \(\pi_\theta(a\mid s)\) falls to \((1-\epsilon)\pi_{\theta_k}(a\mid s)\), decreasing it any further leaves \(L\) unchanged.

In either case, if the probability moves in the direction which makes the objective worse, the min keeps the unclipped term. The clipping removes the incentive to go too far in the favorable direction. It doesn’t guarantee that the new policy will satisfy a KL constraint.

We can now take several steps of minibatch gradient ascent on the same set of trajectories \(\mathcal D_k\). Throughout these steps, we hold \(\pi_{\theta_k}(a_t\mid s_t)\) and \(\hat A_t\) fixed and vary \(\theta\).

#### Estimating the Advantage

How do we get \(\hat A_t\) in the first place? Recall that we can subtract a baseline from the reward-to-go. If we approximate \(V^{\pi_{\theta_k}}\) by a parameterized function \(V_{\phi_k}\), a simple estimate of the advantage is

$$
\hat A_t=\hat R_t-V_{\phi_k}(s_t).
$$

We can fit the value function to the rewards-to-go by minimizing the mean-squared error,

$$
\phi_{k+1}=\arg\min_\phi\mathbb E_{s_t,\hat R_t\sim\pi_{\theta_k}}
\left[\left(V_\phi(s_t)-\hat R_t\right)^2\right].
$$

The policy \(\pi_\theta\) is called the **actor**, and the value function \(V_\phi\) is called the **critic**. In practice, PPO often uses \(V_{\phi_k}\) to compute \(\hat A_t\) by **Generalized Advantage Estimation (GAE)**. Once we’ve computed \(\hat A_t\), the rest of the policy update is the same regardless of how we estimated it.

### GRPO

When the policy is a large language model, the cost of training the critic can be comparable to that of training the actor. Can we estimate a baseline directly from the returns in \(\mathcal D_k\)?

This is the idea behind **Group Relative Policy Optimization (GRPO)**, introduced in [DeepSeekMath](https://arxiv.org/abs/2402.03300) in 2024 and subsequently used to train [DeepSeek-R1-Zero](https://arxiv.org/abs/2501.12948).

Here, \(s_0\) is the prompt, \(s_t\) consists of the prompt and the first \(t\) tokens generated by the policy, and \(a_t\) is the next token. We’ll consider the case where we receive a single reward at the end of the trajectory. In this case, \(\hat R_t=R(\tau)\) for all \(t\).

**1. Estimating the Baseline.** Fix \(s_0\) and collect a group of trajectories \(\mathcal D_k(s_0)=\{\tau_i\}_{i=1}^N\) by running \(\pi_{\theta_k}\) independently \(N\) times from \(s_0\). We can estimate \(V^{\pi_{\theta_k}}(s_0)\) with the sample mean

$$
\bar R=\frac{1}{N}\sum_{i=1}^N R(\tau_i).
$$

**2. Estimating the Advantage.** GRPO subtracts the group mean from each return and divides by the standard deviation of the returns in the group,

$$
\begin{aligned}
\sigma_R&=\sqrt{\frac{1}{N}\sum_{i=1}^N\left(R(\tau_i)-\bar R\right)^2},\\
\hat A_{i,t}&=\frac{R(\tau_i)-\bar R}{\sigma_R}.
\end{aligned}
$$

If all the returns are the same, we set the weights to zero. Otherwise, the sign of \(\hat A_{i,t}\) tells us whether the return of \(\tau_i\) was above or below average for this particular \(s_0\).

Recall that with a critic, \(\hat R_t-V_{\phi_k}(s_t)\) can vary from one timestep to the next even when \(\hat R_t\) is constant. The group mean estimates the value of the initial state alone, so every action in \(\tau_i\) gets the same weight. Also, \(R(\tau_i)\) enters into its own baseline through \(\bar R\), so the argument we gave for a purely state-dependent baseline doesn’t apply directly here.

**3. Updating the Policy.** Let \(T_i\) be the last timestep of \(\tau_i\), so that there are \(T_i+1\) actions in the trajectory. Write \((s_{i,t},a_{i,t})\) for the state and action at time \(t\) in \(\tau_i\). Using the simplified form of the PPO-Clip objective, the contribution of this group to the policy update, omitting the KL penalty, is

$$
\frac{1}{N}\sum_{i=1}^N\frac{1}{T_i+1}\sum_{t=0}^{T_i}
\min\left(
\frac{\pi_\theta(a_{i,t}\mid s_{i,t})}{\pi_{\theta_k}(a_{i,t}\mid s_{i,t})}
\hat A_{i,t},\,g(\epsilon,\hat A_{i,t})\right).
$$

Although the advantage estimate is the same at every timestep in \(\tau_i\), we still compute and clip the probability ratio separately for each action.

The original GRPO objective also includes a KL penalty measuring how far \(\pi_\theta\) has moved from a reference policy \(\pi_{\mathrm{ref}}\). The two comparisons serve different purposes. We update \(\pi_{\theta_k}\) each time we collect a new batch of trajectories, while \(\pi_{\mathrm{ref}}\) can stay fixed throughout training.

#### A Few Variations on GRPO

**1. Sampling.** A group with identical returns contributes nothing to the gradient of the clipped objective. [DAPO](https://arxiv.org/abs/2503.14476) uses dynamic sampling to collect a batch of groups with nonzero reward variance.

**2. Normalization.** The factor \(1/(T_i+1)\) determines how much weight we give each action in \(\tau_i\), and \(1/\sigma_R\) scales the weights of all the actions in a group. [Dr. GRPO](https://arxiv.org/abs/2503.20783) replaces \(T_i+1\) by a constant and drops the division by \(\sigma_R\).

**3. Clipping.** [Group Sequence Policy Optimization (GSPO)](https://arxiv.org/abs/2507.18071) clips a single ratio for the whole trajectory. Recall the expression for \(P(\tau\mid\theta)\) we derived at the beginning of this article. Since the initial state distribution and the transition probabilities are independent of \(\theta\), they cancel in the ratio, giving us

$$
\left(\frac{P(\tau_i\mid\theta)}{P(\tau_i\mid\theta_k)}\right)^{\frac{1}{T_i+1}}
=\left(\prod_{t=0}^{T_i}
\frac{\pi_\theta(a_{i,t}\mid s_{i,t})}{\pi_{\theta_k}(a_{i,t}\mid s_{i,t})}
\right)^{\frac{1}{T_i+1}}.
$$

So the length-normalized ratio used by GSPO is just the geometric mean of the action probability ratios we used in PPO.

## References

- OpenAI Spinning Up, [Intro to Policy Optimization](https://spinningup.openai.com/en/latest/spinningup/rl_intro3.html)
- OpenAI Spinning Up, [Trust Region Policy Optimization](https://spinningup.openai.com/en/latest/algorithms/trpo.html) and [Proximal Policy Optimization](https://spinningup.openai.com/en/latest/algorithms/ppo.html)
- Schulman et al., [Trust Region Policy Optimization](https://arxiv.org/abs/1502.05477)
- Schulman et al., [High-Dimensional Continuous Control Using Generalized Advantage Estimation](https://arxiv.org/abs/1506.02438)
- Schulman et al., [Proximal Policy Optimization Algorithms](https://arxiv.org/abs/1707.06347)
- Shao et al., [DeepSeekMath: Pushing the Limits of Mathematical Reasoning in Open Language Models](https://arxiv.org/abs/2402.03300), Section 4.1
- Hands-on Modern RL, [GRPO and Its Variants](https://walkinglabs.github.io/hands-on-modern-rl/chapter18_grpo/grpo-family)
